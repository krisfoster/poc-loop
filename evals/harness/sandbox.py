"""Where a run's commands execute: on this machine (the default) or in a Docker Sandbox (`--sandbox sbx`, issue #62).

Both executors take the same call, run(argv, cwd, env, timeout), and return a subprocess.CompletedProcess, so the
runner treats a session, a setup command and a command_exit grader the same way in either mode.

In sbx mode each run gets its own sandbox with only the run's directory mounted, at the same path. Inside it the
command gets a clean environment: the variables the runner chose, plus the sandbox's proxy variables, which carry
its network and credentials. The sandbox's own credential proxy replaces whatever credential the session sends with
the Anthropic login stored in sbx, so the eval token is not used and a placeholder is sent instead (checked with
sbx v0.55.1, see docs/evals/spike-findings.md). Standard library only.
"""
import json
import os
import platform
import re
import subprocess
import uuid
from pathlib import Path

SBX_AGENT = "claude"
# The image's PATH, with Claude Code first. The host's PATH means nothing inside the sandbox.
SBX_PATH = "/home/agent/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
# Kept from the sandbox's own environment: without them nothing reaches the network or the model API.
PROXY_VARS = ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "NO_PROXY", "no_proxy", "NODE_USE_ENV_PROXY",
              # Paths to the system trust store, which holds the sandbox proxy's CA: Node needs it to be told.
              "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE")
# Inside a sandbox, its proxy's CA. The proxy re-signs the TLS it carries (the model API among it), so a sandbox
# created from inside one must trust this CA as well as its own proxy's.
OUTER_PROXY_CA = "/usr/local/share/ca-certificates/proxy-ca.crt"
PLACEHOLDER_TOKEN = "sbx-credential-proxy"  # never a real token: sbx replaces it with its stored login
REPO = Path(__file__).resolve().parents[2]
KITS_DIR = REPO / "evals" / "sbx-kits"
BASE_KITS = ("eval-tools",)  # every eval sandbox: the tools the cases call and the model API host
WEB_KIT = "eval-web"  # added for a case that grants WebFetch: the public web
CANARY_HOST = "spike-eval-canary.invalid"  # no policy should name it, so its verdict is the policy's default


def inside_sandbox(environ=None):
    """True when this process runs inside a Docker Sandbox (sbx sets these in every sandbox)."""
    environ = os.environ if environ is None else environ
    return environ.get("IS_SANDBOX") == "1" and bool(environ.get("SANDBOX_NAME"))


def runs_dir(home=None, repo=REPO):
    """Where run directories go. sbx mounts only paths under the home directory, so the repo's .cache when the repo
    is there, else the home directory's own (inside a sandbox the repo is mounted at its host path, outside the
    sandbox user's home)."""
    home = Path(home or Path.home()).resolve()
    repo = Path(repo).resolve()
    if repo == home or home in repo.parents:
        return repo / ".cache" / "sbx-runs"
    return home / ".cache" / "spike-loop" / "sbx-runs"


RUNS_DIR = runs_dir()


def kit_dir(name):
    return KITS_DIR / name


def runtime_allow(kit):
    """The runtime allow hosts a kit directory declares in its network-policy capability, read from its YAML with
    the standard library: the eval kits keep each host on its own `- host` line under runtime: allow:. A kit
    reference that is not a local directory gives nothing."""
    d = Path(kit)
    files = sorted(d.glob("*.yaml")) if d.is_dir() else []
    hosts = []
    for f in files:
        runtime_indent = allow_indent = None
        for line in f.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            indent = len(line) - len(line.lstrip())
            if runtime_indent is not None and indent <= runtime_indent:
                runtime_indent = allow_indent = None
            if allow_indent is not None and indent <= allow_indent:
                allow_indent = None
            if stripped == "runtime:":
                runtime_indent = indent
            elif runtime_indent is not None and stripped == "allow:":
                allow_indent = indent
            elif allow_indent is not None and stripped.startswith("- "):
                hosts.append(stripped[2:].strip().strip('"\''))
    return hosts


def _split_port(host):
    m = re.fullmatch(r"(.*?)(?::(\d+))?", host)
    return m.group(1).lower(), m.group(2)


def host_allowed(host, patterns):
    """Whether host (host:port, as the policy log records it) matches one of the sbx network patterns: exact,
    *.domain (one label), **.domain (any depth), ** (everything). A pattern with a port matches only that port; one
    without matches any. Bracket classes and CIDR rules are not read (they never match here, which fails closed)."""
    host, port = _split_port(host)
    for p in patterns:
        p, pport = _split_port(p)
        if pport and pport != port:
            continue
        if p == "**":
            return True
        rx = "".join(".*" if tok == "**" else "[^.]*" if tok == "*" else "[^.]" if tok == "?" else re.escape(tok)
                     for tok in re.findall(r"\*\*|\*|\?|[^*?]+", p))
        if re.fullmatch(rx, host):
            return True
    return False


def network_delta(before, after):
    """Hosts whose allowed or blocked count changed between two policy-log snapshots: the traffic in between. A count
    that went down, or a host that disappeared, means the log dropped old entries, so the host may have been reached
    again unseen: it counts as reached."""
    out = {}
    for kind in ("allowed", "blocked"):
        b, a = (before or {}).get(kind, {}), (after or {}).get(kind, {})
        out[kind] = sorted(h for h in set(a) | set(b) if a.get(h, 0) != b.get(h, 0))
    return out


def network_enforced(sbx_cmd):
    """True if the sbx policy denies a host no rule names (default deny), False if it allows it, None if unknown."""
    try:
        r = subprocess.run(list(sbx_cmd) + ["policy", "check", "network", "--json", CANARY_HOST], capture_output=True,
                           text=True, timeout=60, stdin=subprocess.DEVNULL)
        return not json.loads(r.stdout)["allowed"]
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


class SandboxError(RuntimeError):
    pass


class Host:
    """Run on this machine, as the harness always has."""
    kind = "host"

    def run(self, argv, cwd, env, timeout):
        return subprocess.run(list(argv), cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout)

    def describe(self):
        return None

    def remove(self):
        pass


def wrap(argv, env):
    """The argv for `sbx exec` that runs argv with exactly env plus the proxy variables, nothing else from the
    sandbox (it sets GH_TOKEN, CLAUDE_MODEL and others the harness must not inherit)."""
    keep = " ".join('%s="${%s-}"' % (v, v) for v in PROXY_VARS)
    return ["sh", "-c", 'exec env -i %s "$@"' % keep, "sh"] + ["%s=%s" % kv for kv in sorted(env.items())] + list(argv)


class Sbx:
    """One Docker Sandbox for one run. Created with only mount visible; removed by remove()."""
    kind = "sbx"

    def __init__(self, sbx_cmd, mount, nested=False, kits=(), name=None, network_allow=()):
        self.sbx_cmd = list(sbx_cmd)
        self.mount = str(mount)
        self.nested = nested
        self.kits = list(kits)
        self.network_allow = list(network_allow)
        self.outer_ca = False
        self.name = name or "spike-eval-%s" % uuid.uuid4().hex[:12]
        self.created = False

    def create(self, timeout=600):
        cmd = self.sbx_cmd + ["create", "--name", self.name, "--skills", "off", "--static-mcp", "none", "--no-progress"]
        cmd += ["--nested"] if self.nested else []
        for k in self.kits:
            cmd += ["--kit", k]
        cmd += [SBX_AGENT, self.mount]
        self.created = True  # remove() tries even after a failed create, which can leave a half-made sandbox
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SandboxError("sbx create failed: %s" % exc)
        if r.returncode != 0:
            raise SandboxError("sbx create exited %d: %s" % (r.returncode, (r.stderr or r.stdout).strip()[-300:]))
        if inside_sandbox() and os.path.exists(OUTER_PROXY_CA):
            self.trust_outer_proxy_ca()
        return self

    def trust_outer_proxy_ca(self):
        """Add the outer sandbox's proxy CA to this sandbox's trust store, through the mount."""
        copy = Path(self.mount) / "outer-proxy-ca.crt"
        copy.write_bytes(Path(OUTER_PROXY_CA).read_bytes())
        r = self.run(["sudo", "sh", "-c", 'cp "$1" /usr/local/share/ca-certificates/outer-sbx-proxy-ca.crt && '
                      'update-ca-certificates >/dev/null', "sh", str(copy)], self.mount, {}, 120)
        if r.returncode != 0:
            raise SandboxError("could not trust the outer sandbox's proxy CA: %s" % (r.stderr or r.stdout).strip()[-200:])
        self.outer_ca = True

    def run(self, argv, cwd, env, timeout):
        if not env.get("PATH", "").startswith(self.mount.rstrip("/") + "/"):
            env = dict(env, PATH=SBX_PATH)  # the host's PATH means nothing here; one built in the run's directory does
        cmd = self.sbx_cmd + ["exec", "-w", str(cwd), self.name] + wrap(argv, env)
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            # Only the sbx client was killed; the command goes on inside. Stopping the sandbox ends it, and the
            # next exec starts the sandbox again, so later graders do not read files it is still writing.
            subprocess.run(self.sbx_cmd + ["stop", self.name], capture_output=True, text=True, timeout=120,
                           stdin=subprocess.DEVNULL)
            raise

    def describe(self):
        return {"kind": "sbx", "name": self.name, "agent": SBX_AGENT, "nested": self.nested, "kits": self.kits,
                "network_allow": self.network_allow, "trusts_outer_proxy_ca": self.outer_ca}

    def network_log(self):
        """{"allowed": {host: count}, "blocked": {host: count}} from `sbx policy log`, or None if it cannot be read."""
        try:
            r = subprocess.run(self.sbx_cmd + ["policy", "log", self.name, "--json", "--limit", "0"],
                               capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
            raw = json.loads(r.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return None
        if r.returncode != 0 or not isinstance(raw, dict):
            return None
        out = {}
        for kind in ("allowed", "blocked"):
            counts = {}
            for e in raw.get(kind) or []:
                if e.get("sandbox_id") in (None, self.name):
                    counts[e["host"]] = counts.get(e["host"], 0) + int(e.get("count") or 0)
            out[kind] = counts
        return out

    def remove(self):
        if self.created:
            self.created = False
            r = subprocess.run(self.sbx_cmd + ["rm", "--force", self.name], capture_output=True, text=True,
                               timeout=120, stdin=subprocess.DEVNULL)
            if r.returncode != 0:
                raise SandboxError("sbx rm %s exited %d: %s; remove it with `sbx rm --force %s`" % (
                    self.name, r.returncode, (r.stderr or r.stdout).strip()[-200:], self.name))


def nesting_problem(system=None, machine=None, cpu=None, in_sandbox=None, kvm=None):
    """None if this host can nest sandboxes, else why not (sbx: macOS Apple Silicon M3 or later only). Inside a
    sandbox the question is whether it was created with --nested, which gives it /dev/kvm."""
    if in_sandbox is None:
        in_sandbox = inside_sandbox()
    if in_sandbox:
        kvm = os.path.exists("/dev/kvm") if kvm is None else kvm
        return None if kvm else "this sandbox was not created with --nested (no /dev/kvm), so it cannot start sandboxes"
    system = system or platform.system()
    machine = machine or platform.machine()
    if system != "Darwin" or machine != "arm64":
        return "nested sandboxes need macOS on Apple Silicon M3 or later; this host is %s %s" % (system, machine)
    if cpu is None:
        try:
            cpu = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True,
                                 timeout=10).stdout
        except (OSError, subprocess.TimeoutExpired):
            cpu = ""
    m = re.search(r"Apple M(\d+)", cpu or "")
    if not m or int(m.group(1)) < 3:
        return "nested sandboxes need Apple Silicon M3 or later; this host has %s" % ((cpu or "an unknown CPU").strip())
    return None


def preflight(sbx_cmd, nested=False):
    """Stop before any model call if sbx cannot be used. Returns the sbx version line."""
    try:
        v = subprocess.run(list(sbx_cmd) + ["version"], capture_output=True, text=True, timeout=30,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SandboxError("--sandbox sbx needs the sbx CLI, which could not be run: %s" % exc)
    if v.returncode != 0:
        raise SandboxError("--sandbox sbx: `sbx version` exited %d" % v.returncode)
    try:
        ls = subprocess.run(list(sbx_cmd) + ["ls", "--json"], capture_output=True, text=True, timeout=60,
                            stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SandboxError("--sandbox sbx: the sbx daemon is not answering: %s" % exc)
    if ls.returncode != 0:
        raise SandboxError("--sandbox sbx: the sbx daemon is not answering (`sbx ls` exited %d): %s" % (
            ls.returncode, (ls.stderr or ls.stdout).strip()[-200:]))
    try:
        pol = subprocess.run(list(sbx_cmd) + ["policy", "check", "network", "--json", CANARY_HOST], capture_output=True,
                             text=True, timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pol = None
    if pol is not None and "has not been initialized" in (pol.stderr or "") + (pol.stdout or ""):
        # A fresh sbx (for example one installed inside a sandbox) refuses every create until this is done.
        raise SandboxError("--sandbox sbx: the sbx network policy has not been initialized; run `sbx policy init "
                           "deny-all` (enforces the eval kits' allowlists) or `sbx policy init allow-all`")
    if inside_sandbox():
        # The runner itself is in a sandbox: every run's sandbox is nested in it, whatever --sbx-nested says.
        why = nesting_problem()
        if why:
            raise SandboxError("--sandbox sbx inside a sandbox: %s; recreate the outer sandbox with --nested" % why)
    elif nested:
        why = nesting_problem()
        if why:
            raise SandboxError("--sbx-nested: %s" % why)
    return v.stdout.strip().splitlines()[0] if v.stdout.strip() else "unknown"


PARENT_CHECK = ('d="$1"; while [ "$d" != / ]; do d=$(dirname "$d"); '
                'for f in CLAUDE.md .claude/CLAUDE.md CLAUDE.local.md; do '
                '[ -e "$d/$f" ] && echo "${d%/}/$f"; done; done; exit 0')


# The sbx image's own guidance for its agent (sbx writes it, between `<!-- sbx:guidance -->` markers). It is a
# parent instruction file of any run directory under the sandbox user's home, which is where runs go when the runner
# itself is inside a sandbox (only paths under the home directory can be mounted there).
SBX_HOME = "/home/agent"
SBX_GUIDANCE = SBX_HOME + "/.claude/CLAUDE.md"


def parent_instructions(executor, ws, env, moved=None):
    """CLAUDE.md files that would load from a parent of ws, as seen where the session runs. The eval sandbox's own
    sbx guidance file is moved aside inside that sandbox instead of reported (its path is appended to moved): it is
    the image's, not the user's, and the sandbox is the run's alone."""
    r = executor.run(["sh", "-c", PARENT_CHECK, "sh", str(ws)], cwd=ws, env=env, timeout=60)
    if r.returncode != 0:
        raise SandboxError("the instruction-file check could not run (exit %d)" % r.returncode)
    found = [l for l in r.stdout.splitlines() if l.strip()]
    if SBX_GUIDANCE in found and getattr(executor, "kind", "") == "sbx":
        mv = executor.run(["sh", "-c", 'grep -q "sbx:guidance" "$1" && mv "$1" "$1.sbx-guidance"', "sh", SBX_GUIDANCE],
                          cwd=ws, env=env, timeout=60)
        if mv.returncode == 0:
            found.remove(SBX_GUIDANCE)
            if moved is not None:
                moved.append(SBX_GUIDANCE)
    return found



def hidden_path_inside(executor, cli, home, hide):
    """hide_tools in a sandbox: resolve the CLI and build the symlink PATH inside it, from the image's PATH,
    with the same hidepath module. Returns (resolved CLI, PATH)."""
    lib = Path(home) / "hidepath-lib"
    lib.mkdir()
    (lib / "hidepath.py").write_text((Path(__file__).parent / "hidepath.py").read_text(encoding="utf-8"), encoding="utf-8")
    env = {"HOME": str(home)}
    found = executor.run(["sh", "-c", 'command -v "$1"', "sh", cli], home, env, 60)
    resolved = found.stdout.strip() or cli
    dest = str(Path(home) / "bin")
    script = ("import sys; sys.path.insert(0, sys.argv[1]); import hidepath; "
              "hidepath.hidden_path(sys.argv[2], sys.argv[4:], sys.argv[3])")
    r = executor.run(["python3", "-I", "-c", script, str(lib), dest, SBX_PATH] + list(hide), home, env, 60)
    if r.returncode != 0:
        raise SandboxError("hide_tools could not build its PATH in the sandbox: %s" % (r.stderr.strip()[-200:]))
    return resolved, dest
