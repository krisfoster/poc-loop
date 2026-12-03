# Running the eval harness inside a Docker Sandbox (sbx in sbx)

How to run `evals/run_eval.py run --sandbox sbx` from a session that is itself inside a Docker Sandbox, so that each eval run gets a sandbox nested in the outer one. It covers the setup, what the runner does differently, and the certificate problem Claude Code hits in a nested sandbox, with the fix. Part of issue #62.

Checked on 2026-12-03 with `sbx` v0.55.1 on the host (macOS, Apple Silicon M5), `sbx` v0.55.0 inside the outer sandbox, and Claude Code 2.1.335 in the `claude` agent image. Everything here comes from live runs on that machine; nothing is taken from documentation alone.

## Terms

- **Host:** the Mac, where `sbx` and its daemon normally run.
- **Outer sandbox:** a sandbox created on the host, holding the repo and running the harness.
- **Inner sandbox:** an eval run's sandbox, created by the `sbx` installed inside the outer sandbox.

## Setup

1. **Create the outer sandbox with `--nested`.** Only a nested sandbox has `/dev/kvm`, which `sbx` needs to start sandboxes of its own; a sandbox created without it has none, and `sbx create` inside it cannot work. Nesting needs macOS on Apple Silicon M3 or later.

   ```sh
   sbx create --name eval-outer --nested claude ~/path/to/spike-loop
   ```

2. **Install `sbx` inside it.** The `claude` image does not ship `sbx`, but its apt sources have it:

   ```sh
   sbx exec eval-outer sudo apt-get update
   sbx exec eval-outer sudo apt-get install -y docker-sbx
   ```

   On the day of the test this installed v0.55.0, one release behind the host.

3. **Sign in.** A fresh `sbx` refuses everything with "not signed in to Docker". `sbx login` uses a browser device code: it prints a URL and a one-time code, and the code expires after a few minutes. Run it in a terminal you watch:

   ```sh
   sbx exec -it eval-outer sbx login
   ```

   `sbx login --username <user> --password-stdin` with a Docker access token also works, for unattended use. With no keychain inside the sandbox, `sbx` stores the login on the outer sandbox's disk, protected by file permissions, and says so.

4. **Initialise the network policy.** A fresh `sbx` refuses `sbx create` with "global network policy has not been initialized" until this is done. `run` checks for it first and stops with one line.

   ```sh
   sbx exec eval-outer sbx policy init deny-all
   ```

5. **Run the harness inside.**

   ```sh
   sbx exec -w ~/path/to/spike-loop eval-outer python3 evals/run_eval.py run --sandbox sbx --case poc-log/basic --runs 1
   ```

   No Anthropic login is needed inside. The inner `sbx` has none (`SBX_CRED_ANTHROPIC_MODE=none`), the session sends the runner's placeholder token, and the outer sandbox's credential proxy replaces it with the Anthropic login stored in the host's `sbx`. Runs are billed to that account, as one-level sandbox runs are.

## What the runner does differently inside a sandbox

The runner knows it is inside a sandbox when both `IS_SANDBOX=1` and `SANDBOX_NAME` are set (sbx sets both in every sandbox; `IS_SANDBOX=1` alone is also set by hand in some setups outside sbx, so it is not enough).

- **Nesting check.** `run` stops before any model call if `/dev/kvm` is missing, saying the outer sandbox must be recreated with `--nested`. On the host the check is the CPU (macOS, Apple Silicon M3 or later) and applies only with `--sbx-nested`.
- **Where runs go.** Inside the sandbox the mount policy allows only paths under the sandbox user's home (`/home/agent`). The repo is mounted at its host path, outside it, and `sbx create` refused a directory under it with "mount policy denied". So run directories go to `~/.cache/spike-loop/sbx-runs` inside the outer sandbox instead of the repo's `.cache/sbx-runs`. Results still go to the repo's `--out` directory, so they reach the host.
- **The image's own `CLAUDE.md`.** Every `claude` sandbox has `/home/agent/.claude/CLAUDE.md`: sbx's guidance for its agent (between `<!-- sbx:guidance start -->` markers, about 21 KB). A run directory under `/home/agent` has that file as a parent instruction file, which Claude Code loads, and the harness's parent check refused the run. Inside the eval sandbox, which belongs to the run alone, the runner now moves that one file aside (to `CLAUDE.md.sbx-guidance`) when it carries the sbx marker, and records it in the result's `sandbox_moved_aside`. Any other instruction file above the workspace still stops the run.
- **The outer proxy's CA.** See the next section. The result's `sandbox.trusts_outer_proxy_ca` says whether the runner added it.

## The certificate problem

**Symptom.** The first inner run failed in under three seconds with a result event whose text was:

> API Error: Unable to connect to API: Self-signed certificate detected (SELF_SIGNED_CERT_IN_CHAIN). The certificate comes from an authority Claude Code doesn't trust, usually a TLS-inspecting corporate proxy or a gateway signed by a private CA: set NODE_EXTRA_CA_CERTS to that CA bundle, or add it to the system certificate store

`curl https://api.anthropic.com/` in the same inner sandbox failed too, with verify result 19 (a self-signed certificate in the chain), so the problem is not specific to Claude Code.

**Cause.** Each sandbox sends its traffic through its own sbx proxy, and each sandbox trusts its own proxy's CA: sbx puts it at `/usr/local/share/ca-certificates/proxy-ca.crt` and in the system bundle, and sets `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE` and `REQUESTS_CA_BUNDLE` to that bundle. In the nested case the inner sandbox's traffic leaves through the inner proxy and then through the outer sandbox's proxy. The outer proxy re-signs the TLS to the model API (it does that to put the stored Anthropic credential on the requests), so the certificate the inner sandbox sees is signed by the outer proxy's CA. The inner sandbox trusts only the inner proxy's CA, so the chain fails. The two CAs differ: the `PROXY_CA_CERT_B64` values in the two sandboxes are different certificates.

**Fix.** Make the inner sandbox trust the outer proxy's CA as well. By hand:

```sh
# inside the outer sandbox, with the inner sandbox's mount at ~/run
cp /usr/local/share/ca-certificates/proxy-ca.crt ~/run/outer-ca.crt
sbx exec inner sudo cp ~/run/outer-ca.crt /usr/local/share/ca-certificates/outer-sbx-proxy-ca.crt
sbx exec inner sudo update-ca-certificates
```

The runner does this itself after `sbx create` when it is inside a sandbox and the outer CA file exists (`Sbx.trust_outer_proxy_ca` in `evals/harness/sandbox.py`): it copies the certificate through the run's mount and runs `update-ca-certificates` as root in the inner sandbox. `update-ca-certificates` prints a harmless "rehash: warning: skipping ca-certificates.crt" line.

**What was tested.** In one inner sandbox, a one-line `claude -p` session with the placeholder token:

| Outer CA trusted | `NODE_EXTRA_CA_CERTS` | Result |
|---|---|---|
| no | set (sbx default) | `SELF_SIGNED_CERT_IN_CHAIN` |
| yes | set (sbx default) | connected |
| yes | unset | connected, replied |

So trusting the outer CA in the system store is the fix; Claude Code 2.1.335 reads the system store without `NODE_EXTRA_CA_CERTS`. The runner's clean environment (`env -i`) still keeps `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE` and `REQUESTS_CA_BUNDLE` (paths, not secrets), so tools that only read those variables find the same bundle. `curl` in the inner sandbox went from verify result 19 to an HTTP response once the CA was trusted.

This applies to any TLS the outer proxy re-signs, not only the model API. A tool in an inner sandbox that fails with a certificate error on a host the outer proxy inspects has the same cause and the same fix.

## Network policy inside

The inner `sbx` is signed in to the same Docker organisation, so the organisation's policy applies inside too. On the machine tested that policy has a rule that allows every host, so even after `sbx policy init deny-all` inside, `sbx policy check network` allowed a made-up host, and the eval kits' allowlists were audited from `sbx policy log` rather than enforced (see `evals/README.md`). The inner run's audit recorded `api.anthropic.com` as the only host the session reached.

## Results

`poc-log/basic`, run from inside the outer sandbox: PASS, about $0.005, one inner sandbox created and removed, the guidance file moved aside, the outer CA trusted, and only `api.anthropic.com` reached. The failed attempts before the fixes (no policy initialised, the guidance file, the certificate) cost nothing or under a cent.

## Docker in a sandbox needs none of this

A case that only runs `docker` (for example a `verify.sh` that starts a container) needs no nesting and no `sbx` inside: the `claude` image runs its own Docker engine, and `docker run alpine` worked in a sandbox created without `--nested`. `poc-verify/docker` is that case. Nesting matters only for `sbx` itself or another VM.

## Not covered

- More than two levels of nesting.
- Linux or Windows hosts (nesting is macOS on Apple Silicon M3 or later only).
- Cleaning up: the outer sandbox keeps its `sbx` login on disk until it is removed (`sbx rm`).
- Whether a future `sbx` release makes inner sandboxes trust the outer proxy's CA by itself. If it does, the runner's step is harmless: it adds a certificate the store already has.
