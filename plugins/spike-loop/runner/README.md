# The workflow runner

The runner turns the issue-driven workflow (`docs/async-workflow/spec.md` in the plugin's repository) into an unattended loop: it polls the repository's GitHub issues, picks one transition, runs the matching skill with `claude -p` in a fresh clone inside a Docker Sandbox, and applies what the skill wrote to the issue. The session holds no GitHub credential and cannot reach GitHub; the runner does every GitHub write itself, from outside the sandbox, through `scripts/gh_issue.py`.

## What it needs

- `gh` signed in, or `GH_TOKEN` set: `/spike-loop:setup` stores a fine-grained token in 1Password and writes its `op://` reference as `SPIKE_GH_TOKEN` and `GH_TOKEN` to `~/.config/spike-loop/<owner>-<name>.env` (mode 600, outside the repository). Run the runner with `op run --env-file ~/.config/spike-loop/<owner>-<name>.env -- ...` so the token is in its environment and nowhere else.
- `gitleaks` on `PATH`: the helper refuses a comment that holds a secret only when it is installed, so the runner refuses to start without it.
- `sbx` (Docker Sandboxes) signed in, with a network policy that denies by default (`sbx policy init deny-all`). Under a policy that allows every host, pass `--audit-network`: the runner then reads `sbx policy log` around each session and blocks an issue whose session reached a host outside `spike-loop-session/`'s list. Without `sbx`, `--unsandboxed-ok` runs sessions on this machine; use that only to develop the runner, never for a repository you do not fully trust.
- `spec/workflow.yml` on the default branch with both dollar caps set (`max_budget_usd_per_session`, `max_budget_usd_per_feature`). The runner reads the file from the default branch through its own bare clone, so a change takes effect through a merge, and a branch cannot raise its own caps.
- A wired project on the default branch (`scripts/phase.py`, the phase guide): an agreed Shape in `spec/PROJECT.md`, an agreed design in `spec/DESIGN.md`, Project rules at version 1.0.0 or later in `spec/CONSTITUTION.md`, the feature issue template, and the `state:refining` label on the repository. The runner refuses to start otherwise and says which marker is missing and which command adds it; it also stops when a later pass finds one gone.
- The default branch protected so a pull request is required (`/spike-loop:setup` checks and warns).

## Running it

```
op run --env-file ~/.config/spike-loop/owner-name.env -- sh "<plugin>/runner/runner" --repo owner/name --audit-network
```

`<plugin>` is the plugin's installed path (`claude plugin list` shows it) or a checkout's `plugins/spike-loop`. The runner's home is `~/.local/share/spike-loop/<owner>/<name>/` (or `SPIKE_LOOP_HOME`); it holds `config.yml` (the copy of `spec/workflow.yml`), `runs.log`, `runner.lock`, `gitleaks.toml` (the secret-scan config the runner writes on every start: the default rules, no allowlist, ADR 0003), `control.git`, `pending/` (ADRs waiting for their feature's implement run), numbered by the runner when a refine run delivers them: a number held on the default branch, on a feature branch or in another issue's `pending/` folder is never reused, and the new number is carried into the body, the comment and the other ADRs and `runs/` (one directory per session, deleted on success, kept on failure for reading).

A blocked `implement` run that ended with a result line keeps its work: the runner pushes its feature branch (and opens no pull request) when it has commits beyond the default branch and a gitleaks scan of those commits, run in `control.git` with `gitleaks.toml`, finds no secret; otherwise it posts a comment saying the branch was not pushed and why, and the issue stays `state:blocked`.

Other modes:

- `--once refine 12`, `--once implement 12`, `--once deps`, `--once audit`: one transition, then exit. `audit` runs only this way (D20).
- `--probe`: the P6 probe of the sandboxed session shape. It needs `sbx` signed in and nothing else: no token, no `spec/workflow.yml`, no clone. It checks three things inside a sandbox over an empty repository and prints one `probe:` line for each: a command can write to the mounted run directory and the file lands on the host; the session's environment holds no credential-like variable (`GH_TOKEN`, anything with `TOKEN`, `SECRET`, `PASSWORD` or `API_KEY` in its name); and a help call through the plugin exits 0 without reaching a host outside the kit's allowlist. It ends with `probe: pass` or `probe: fail: <reasons>`. Run it once before the first unattended session. Under an organisation policy that allows every host (one did on the maintainer's machine, `docs/async-workflow/findings.md` P6), add `--audit-network` to the probe as to the runner. The audit accepts the kit's hosts plus the claude agent kit's own (`*.anthropic.com`, `*.docker.internal` and the exact host `platform.claude.com`, which a 22-minute session reached and which we could not trace to a cause, #132); anything else, a GitHub host first of all, fails the probe or blocks the issue.
- `--max-loops N`: stop after N queue passes (tests).

From cron or a Pane loop, start it every few minutes with the same command: a second copy refuses to start while the first holds `runner.lock`.

## One runner per repository

Run one runner per repository. A second runner on the same repository is unsupported (the word `spec/PROJECT.md` Shape uses), and nothing in the runner makes it safe.

- `runner.lock` stops a second copy on one machine, as [described above](#running-it). It is a file on that machine: nothing stops a runner on a second machine.
- The `in-progress` claim label guards against a second runner started by mistake, not on purpose. A claim that starts after the first one's label is written loses, and the second runner skips the issue.
- The claim is not atomic (D18). Two claims in the same second can both win, and the result is a duplicated run: two sessions working the same issue. In the race trial both claims printed `claimed` in six of six runs (`docs/async-workflow/findings.md`, "P4: the claim under a race").

## Reading `runs.log`

One JSON object per line: `{"kind": "run", "at": ..., "issue": 12, "skill": "implement", "cost": 1.23, "result": "Result: state:pr-open", "ok": true, "run_dir": null}`. A `cost` of `null` means the session left no cost figure (a timeout or a crash); the budget check counts it as the session cap. A `{"kind": "reset", "issue": 12}` line is written when a person has moved an issue out of `state:blocked`: the feature's spend is summed from the last reset.

## The web

A session has no web. The runner starts every session with `--disallowedTools WebFetch WebSearch`, so the reviewer agents (`reviewer`, `security-reviewer`, `design-reviewer`), which declare those tools for use at a desk, cannot fetch a page in the sandbox. The flag binds subagents, not only the session itself, and it is needed even under `--permission-mode dontAsk`: a documentation host such as `flask.palletsprojects.com` is pre-approved for `WebFetch`, so without the denial a reviewer's fetch succeeded and the network audit counted it as a breach (#116, probed on 2026-12-07). A reviewer that wanted a docs page checks the claim against the code instead, or says it could not check it. The sandbox's allowlist is still the model API and the kit's hosts, so a host the allowlist does not name is blocked or flagged even if a tool somehow reached it.

## When an issue is blocked

The last comment on the issue says why: the rounds ran out, no progress, a cap, a timeout, a refused call, an untrusted edit, a stale claim, a rejected pull request, or a runner failure. Fix the cause (edit the spec, fix the code on the `feature/<n>-<slug>` branch, raise a cap through a merge), then remove `state:blocked` and set the state to resume from (`state:refining` or `state:ready-to-implement`). The runner writes a `reset` line and picks it up on its next pass. Never set `in-progress` by hand; if a run died, the runner releases the claim after `stale_claim_hours`.

## When a pull request merges

The pull request says `Fixes #<n>`, so the merge closes the issue. On its next pass the runner removes `state:pr-open` and `in-progress` from that closed issue, so a closed issue carries no state label; "done" means the issue is closed. The runner reads the latest 100 pull requests and one page of 100 closed `state:pr-open` issues, so an issue whose merged pull request is older than that reads as not found and keeps its label (remove it by hand). A closed issue whose pull request was closed without a merge, is still open or is not found is left alone, with no comment and no block; an open issue is never cleaned up this way.

## Stopping it

Send `SIGTERM` or `Ctrl-C`: the runner finishes nothing in flight (the session's own `timeout` ends it), removes its lock and exits. An issue it held is released by the stale check on the next start, or by hand with `python3 "<plugin>/scripts/gh_issue.py" release <n>`.

## What the runner never does

Push anything but `feature/<n>-<slug>` branches; set `state:pr-open` before the pull request exists; run git inside a clone a session has written to (it fetches the branch from the clone into its control clone, with hooks disabled, and pushes from there); merge; read an issue body or comment from someone without write permission into a session; pass `GH_TOKEN` into a session.
