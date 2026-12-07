"""Run one case in an isolated headless Claude Code session and capture what happened.

Isolation (docs/evals/spec.md, harness requirement 2): a clean environment, a temporary
HOME, CLAUDE_CONFIG_DIR and XDG_CONFIG_HOME, the subscription token passed as
CLAUDE_CODE_OAUTH_TOKEN, a setting that stops file tools reading outside the working
directory, and the plugin loaded from a copy of the working tree that contains only
plugin directories (no evals, docs, tests, .env or .git). The only variable inherited
from the maintainer's environment is PATH. Every run's system/init event is checked
against an allowlist (events.check_isolation).
"""
import copy
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional

from . import events as ev
from . import graders as graders_mod
from . import hidepath
from . import sandbox as sandbox_mod
from .cases import Case

TOKEN_VAR = "SPIKE_EVALS_OAUTH_TOKEN"
PLUGIN_ROOT = Path(__file__).resolve().parents[2] / "plugins" / "spike-loop"  # the marketplace entry's source (#39)
PLUGIN_DIRS = (".claude-plugin", "agents", "skills", "commands", "hooks", "assets", "scripts", "constitutions", "architecture",
               "templates", "runner")
SNAPSHOT_SKIP = (".git", ".claude", ".venv", "node_modules")  # .claude: runs create it; .venv, node_modules: setup
BROAD_TOOLS = ("Bash", "WebFetch", "WebSearch")
WEB_TOOLS = ("WebFetch", "WebSearch")
# A Bash pattern that starts with one of these runs arbitrary code, whatever follows it.
INTERPRETERS = {"sh", "bash", "zsh", "dash", "fish", "env", "xargs", "eval", "exec", "sudo", "python", "python3",
                "node", "perl", "ruby", "php", "curl", "wget", "ssh", "scp", "nc", "npx", "uvx", "pipx", "osascript",
                # project runners: each runs whatever the project (or the model) puts in it
                "uv", "npm", "go", "poetry", "timeout", "make",
                "rsync", "tar"}  # rsync -e, tar --to-command and --use-compress-program run any command
BASE_DATE = "2026-01-01T00:00:00Z"  # fixture commits get fixed dates, so a fixture's base commit has a fixed sha
THEN_DATE = "2026-01-02T00:00:00Z"
UV_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "uv"  # repo root, gitignored, outside evals/ (scanned for secrets)
SETTINGS = {"permissions": {"blockReadsOutsideWorkingDirectories": True}}


class RunnerError(RuntimeError):
    pass


def load_token(repo_root):
    """Token from the environment, else from the repo .env (a value or an op:// reference). Never printed.

    Returns (token, is_plaintext_in_env_file). The repo rule is that .env holds 1Password references.
    """
    value, from_file = os.environ.get(TOKEN_VAR, ""), False
    if not value:
        env_file = Path(repo_root) / ".env"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith(TOKEN_VAR + "="):
                    value = line.split("=", 1)[1].strip().strip("'\"")
                    from_file = True
                    break
    if value.startswith("op://"):
        try:
            value = subprocess.run(["op", "read", value], capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            raise RunnerError("%s is a 1Password reference but `op read` failed" % TOKEN_VAR)
        from_file = False
    if not value:
        raise RunnerError("%s is not set in the environment or in .env" % TOKEN_VAR)
    return value, from_file


def broad_grants(case):
    """Tool grants that run on the maintainer's machine without an OS sandbox."""
    out = []
    for t in list(case.allowed_tools) + list((case.first_session or {}).get("allowed_tools", [])):
        base = t.split("(", 1)[0]
        if base not in BROAD_TOOLS:
            continue
        if t == base:
            out.append(t)
        elif base == "Bash":
            inner = t[len("Bash("):].rstrip(")").strip()
            word = inner.split()[0] if inner.split() else ""
            # An interpreter grant is broad unless it names one exact command (no wildcard anywhere).
            if word.startswith("*") or (word in INTERPRETERS and "*" in inner):
                out.append(t)
        elif t.startswith(base + "(*"):
            out.append(t)
    # A command_exit grader runs files in the workspace, which the model may have written.
    graders = list(case.graders) + list((case.first_session or {}).get("graders", []))
    out += ["command_exit grader: %s" % " ".join(gs["argv"]) for gs in graders if gs.get("type") == "command_exit"]
    out += ["setup command: %s" % " ".join(cmd) for cmd in case.setup]  # run on this machine before the session
    out += ["between command: %s" % " ".join(cmd) for cmd in case.between]  # run between the two sessions
    return out


def check_parent_instructions(ws):
    """CLAUDE.md files load from every parent of the working directory. Return any found above ws."""
    found = []
    for parent in Path(os.path.realpath(str(ws))).parents:
        for rel in ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md"):
            if (parent / rel).exists():
                found.append(str(parent / rel))
    return found


def build_plugin_copy(repo_root, dest):
    repo_root, dest = Path(repo_root), Path(dest)
    listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=str(repo_root),
                            capture_output=True, check=True).stdout.decode("utf-8")
    n = 0
    for rel in listed.split("\0"):
        if not rel or rel.split("/")[0] not in PLUGIN_DIRS or "__pycache__" in rel:
            continue
        src = repo_root / rel
        if src.is_file():
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src), str(target))
            n += 1
    if n == 0:
        raise RunnerError("no plugin files found under %s" % repo_root)
    return dest


def plugin_version(plugin_dir):
    try:
        return json.loads((Path(plugin_dir) / ".claude-plugin" / "plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return None


def snapshot(root):
    snap = {}  # type: Dict[str, str]
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(str(root)):
        dirnames[:] = [d for d in dirnames if d not in SNAPSHOT_SKIP]
        for name in filenames:
            p = Path(dirpath) / name
            if p.is_symlink() or not p.is_file():
                continue
            snap[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


def temp_dirs(session_tmp=None):
    """Where a session's `mktemp -d` can put a directory on this machine: inside a Claude Code Bash call it is the
    user's temp dir (macOS: `getconf DARWIN_USER_TEMP_DIR`), not the TMPDIR given to the session (observed
    2026-12-01, issue #29), so all of them are watched: that dir, /tmp and the session's TMPDIR."""
    out = []
    try:
        r = subprocess.run(["getconf", "DARWIN_USER_TEMP_DIR"], capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            out.append(Path(r.stdout.strip()))
    except (OSError, subprocess.TimeoutExpired):
        pass
    out.append(Path("/tmp"))
    if session_tmp is not None:
        out.append(Path(session_tmp))
    seen, dirs = set(), []
    for d in out:
        real = os.path.realpath(str(d))
        if real not in seen and os.path.isdir(real):
            seen.add(real)
            dirs.append(Path(real))
    return dirs


def temp_entries(dirs):
    """The `tmp.*` directories (what `mktemp -d` makes) in the watched temp dirs."""
    found = set()
    for d in dirs:
        try:
            names = os.listdir(str(d))
        except OSError:
            continue
        found.update(str(d / n) for n in names if n.startswith("tmp.") and os.path.isdir(str(d / n)))
    return found


def _copy_match(path, snapshots):
    """(any, all): whether a non-empty file in the directory has the same path and content as a workspace file
    in one of the snapshots (a copy of the repo), and whether every file in it does. Empty files never count."""
    known = {}
    for snap in snapshots:
        for rel, digest in snap.items():
            known.setdefault(rel, set()).add(digest)
    empty_digest = hashlib.sha256(b"").hexdigest()
    hit, every = False, True
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if d not in SNAPSHOT_SKIP]
        for name in filenames:
            p = Path(dirpath) / name
            if p.is_symlink() or not p.is_file():
                every = False
                continue
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            if digest in known.get(str(p.relative_to(path)), ()):
                hit = hit or digest != empty_digest
            else:
                every = False
    return hit, hit and every


def temp_leftovers(before, dirs, snapshots):
    """New `tmp.*` directories since before, each {"path", "empty", "copy", "removed"}. An empty one is removed
    (rmdir), and so is a copy of the workspace made only of its files. Anything else is left and recorded:
    another process can make a tmp.* directory at the same time, so a packager suite should run one run at a time."""
    out = []
    for path in sorted(temp_entries(dirs) - set(before)):
        try:
            empty = not os.listdir(path)
        except OSError:
            continue
        copy_, only_ours = (False, False) if empty else _copy_match(path, snapshots)
        removed = False
        if empty or only_ours:
            try:
                os.rmdir(path) if empty else shutil.rmtree(path)
                removed = True
            except OSError:
                pass
        out.append({"path": path, "empty": empty, "copy": copy_, "removed": removed})
    return out

def diff_snapshots(before, after):
    return {
        "added": sorted(set(after) - set(before)),
        "modified": sorted(k for k in before if k in after and before[k] != after[k]),
        "deleted": sorted(set(before) - set(after)),
    }


def _git(args, cwd, home, date=None):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1"}
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    return subprocess.run(["git", "-c", "user.email=eval@example.test", "-c", "user.name=eval"] + args,
                          cwd=str(cwd), env=env, capture_output=True, text=True)


def make_workspace(fixture_dir, ws, use_git, home, then_dir=None, then_commit=False):
    """Copy the fixture and commit it (fixed date). Then copy the optional second layer over it, with {base}
    replaced by the base commit's sha in its text files, and commit it if asked. Returns the base sha or None."""
    shutil.copytree(str(fixture_dir), str(ws))
    base = None
    if use_git:
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "--allow-empty", "-m", "fixture"]):
            r = _git(args, ws, home, BASE_DATE)
            if r.returncode != 0:
                raise RunnerError("fixture git step %s failed: %s" % (args[0], r.stderr.strip()[:200]))
        base = _git(["rev-parse", "HEAD"], ws, home).stdout.strip()
    if then_dir is not None:
        for src in sorted(Path(then_dir).rglob("*")):
            if not src.is_file():
                continue
            dest = ws / src.relative_to(then_dir)
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = src.read_bytes()
            if base and b"{base}" in data:
                data = data.replace(b"{base}", base.encode("ascii"))
            dest.write_bytes(data)
            shutil.copymode(str(src), str(dest))
        if then_commit and use_git:
            for args in (["add", "-A"], ["commit", "-q", "-m", "then"]):
                r = _git(args, ws, home, THEN_DATE)
                if r.returncode != 0:
                    raise RunnerError("then layer git step %s failed: %s" % (args[0], r.stderr.strip()[:200]))
    return base


def run_setup(commands, ws, home, executor=None, uv_cache=UV_CACHE):
    """Run in the workspace with only PATH, HOME and a uv cache. In a sandbox the cache is the run's own: a
    shared one would let one run's session change what later runs install."""
    executor = executor or sandbox_mod.Host()
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "UV_CACHE_DIR": str(uv_cache), "UV_NO_PROGRESS": "1",
           "NO_COLOR": "1"}
    Path(uv_cache).mkdir(parents=True, exist_ok=True)
    for cmd in commands:
        try:
            r = executor.run(cmd, ws, env, 600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RunnerError("setup command %s failed: %s" % (cmd[0], exc))
        if r.returncode != 0:
            raise RunnerError("setup command %s exited %d: %s" % (cmd[0], r.returncode, (r.stderr or r.stdout).strip()[-200:]))


def list_worktrees(ws, home, executor=None):
    """Worktrees other than ws, with their status. After a sandboxed session git runs in the sandbox: the model
    may have set core.fsmonitor or a filter in the repo, which git would otherwise run on the host."""
    if executor is not None and executor.kind != "host":
        def git(args, cwd):
            return sandbox_git(executor, args, cwd, home)
    else:
        def git(args, cwd):
            return _git(args, cwd, home)
    r = git(["worktree", "list", "--porcelain"], ws)
    if r.returncode != 0:
        return []
    paths = [l.split(" ", 1)[1] for l in r.stdout.splitlines() if l.startswith("worktree ")]
    out = []
    for p in paths:
        if os.path.realpath(p) == os.path.realpath(str(ws)):
            continue
        status = git(["status", "--porcelain"], p).stdout.splitlines() if os.path.isdir(p) else []
        out.append({"path": os.path.relpath(p, str(ws)) if p.startswith(str(ws)) else p, "status": status})
    return out


def isolated_env(home, token):
    home = str(home)
    return {
        "PATH": os.environ.get("PATH", ""),
        "TERM": "xterm",
        "HOME": home,
        "CLAUDE_CONFIG_DIR": os.path.join(home, "cc"),
        "XDG_CONFIG_HOME": os.path.join(home, "xdg"),
        "TMPDIR": os.path.join(home, "tmp"),
        # A python3 the session runs from the plugin copy (spec_lint, phase) must not write __pycache__ into it:
        # the post-run check counts any change to the plugin copy as an invalid run (seen in the #91 live runs).
        "PYTHONDONTWRITEBYTECODE": "1",
        "CLAUDE_CODE_OAUTH_TOKEN": token,
    }


def expand_env(extra, ws, run_dir):
    """A case's env field with its placeholders filled in: {workspace} is the run's workspace and {run_dir} the
    run's directory (the same paths inside a sandbox, which mounts the run's directory where it is)."""
    out = {}  # type: Dict[str, str]
    for name, value in extra.items():
        out[name] = value.replace("{workspace}", str(ws)).replace("{run_dir}", str(run_dir))
    return out


def prepend_path(env, directory, sandbox, hidden):
    """PATH with directory first. The rest is the PATH the session would have had: on the host the inherited one
    (or the hide_tools directory), in a sandbox the image's PATH, since the host's means nothing there."""
    rest = env["PATH"] if sandbox is None or hidden else sandbox_mod.SBX_PATH
    return str(directory) + os.pathsep + rest


PLUGIN_ID = "spike-loop@spike-loop"


def install_plugin(claude_cmd, source, home, executor=None):
    """Install the plugin from a marketplace (a GitHub owner/repo, or a local path) into the run's isolated
    config, as a user would. The token is not passed: installing needs none. Returns (install path, git sha).
    In a sandbox a local path must be inside the run's directory, the only host path it can see."""
    executor = executor or sandbox_mod.Host()
    env = isolated_env(home, "")
    del env["CLAUDE_CODE_OAUTH_TOKEN"]
    for args in (["plugin", "marketplace", "add", source], ["plugin", "install", PLUGIN_ID]):
        try:
            r = executor.run(list(claude_cmd) + args, home, env, 300)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RunnerError("%s failed: %s" % (" ".join(args[:3]), exc))
        if r.returncode != 0:
            raise RunnerError("%s failed: %s" % (" ".join(args[:3]), (r.stderr or r.stdout).strip()[:300]))
    entry = json.loads((Path(home) / "cc" / "plugins" / "installed_plugins.json").read_text())["plugins"][PLUGIN_ID][0]
    return Path(entry["installPath"]), entry.get("gitCommitSha")


class SandboxConfig:
    """What --sandbox sbx asks for. make() gives one sandbox, not yet created, for one run's directory.

    Every sandbox gets the repo's eval-tools kit; a case that grants WebFetch also gets eval-web, and a case's
    sandbox_kits are added by name from evals/sbx-kits. kits (from --sbx-kit) come last. The network allowlist the
    run is audited against is the union of the runtime hosts those kits declare. enforced says whether the sbx
    policy denies hosts no rule names (True), allows them (False: the allowlist is audited, not enforced), or is
    unknown (None)."""

    def __init__(self, sbx_cmd=("sbx",), nested=False, kits=(), enforced=None):
        self.sbx_cmd, self.nested, self.kits, self.enforced = tuple(sbx_cmd), nested, tuple(kits), enforced

    def kits_for(self, case):
        names = list(sandbox_mod.BASE_KITS)
        if case is not None and any(t == "WebFetch" or t.startswith("WebFetch(") for t in case.allowed_tools
                                    + list((case.first_session or {}).get("allowed_tools", []))):
            names.append(sandbox_mod.WEB_KIT)
        names += [k for k in (case.sandbox_kits if case is not None else []) if k not in names]
        return [str(sandbox_mod.kit_dir(n)) for n in names] + list(self.kits)

    def make(self, mount, case=None):
        kits = self.kits_for(case)
        allow = []
        for k in kits:
            allow += [h for h in sandbox_mod.runtime_allow(k) if h not in allow]
        return sandbox_mod.Sbx(self.sbx_cmd, mount, self.nested, kits, network_allow=allow)


def audited_session(executor, sandbox, result_key, result, *session_args, resume=None):
    """_session, with the sandbox's policy log read before and after. Hosts the session reached outside the
    kits' allowlist make an ok run invalid; reached and blocked hosts are recorded either way."""
    if sandbox is None:
        return _session(*session_args, executor, resume=resume)
    before = executor.network_log()
    out = list(_session(*session_args, executor, resume=resume))
    after = executor.network_log()
    if before is None or after is None:
        result[result_key] = {"error": "sbx policy log could not be read", "enforced": sandbox.enforced}
        if sandbox.enforced is not True and out[5] == "ok":
            # Nothing enforces the allowlist and nothing could check it: the run cannot count.
            out[5], out[6] = "invalid", "the network audit could not read sbx policy log and the policy is not default-deny"
        return tuple(out)
    delta = sandbox_mod.network_delta(before, after)
    outside = [h for h in delta["allowed"] if not sandbox_mod.host_allowed(h, executor.network_allow)]
    result[result_key] = {"reached": delta["allowed"], "blocked": delta["blocked"], "outside_allowlist": outside,
                          "enforced": sandbox.enforced}
    if outside and out[5] == "ok":
        out[5], out[6] = "invalid", "the session reached hosts outside the network allowlist: %s" % ", ".join(outside)
    return tuple(out)


def sandbox_git(executor, args, cwd, home):
    env = {"HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1"}
    return executor.run(["git", "-c", "user.email=eval@example.test", "-c", "user.name=eval"] + list(args), cwd, env, 120)


def grader_ctx(executor, sandbox, tmp):
    """Extra grader context for a sandboxed run: command_exit graders and git run in the sandbox, each with a
    fresh HOME inside the run's directory, and file graders refuse paths that resolve outside the workspace.
    Empty for a host run, whose graders work as before."""
    if sandbox is None:
        return {}
    counter = [0]

    def fresh_home():
        counter[0] += 1
        home = Path(tmp) / ("grader-home-%d" % counter[0])
        home.mkdir()
        return home

    def run(argv, cwd, timeout):
        r = executor.run(argv, cwd, {"HOME": str(fresh_home())}, timeout)
        if r.returncode == 125:  # sbx could not run it: not an exit code of the command
            raise OSError("sbx could not run the command (exit 125)")
        if r.returncode == 127:  # a missing command, or the command's own 127: tell them apart
            found = executor.run(["sh", "-c", 'command -v "$1"', "sh", argv[0]], cwd, {"HOME": str(fresh_home())}, 60)
            if found.returncode != 0:
                raise OSError("%s not found in the sandbox" % argv[0])
        return r.returncode

    def git(args, cwd):
        return executor.run(["git"] + list(args), cwd, {"HOME": str(fresh_home()), "GIT_CONFIG_NOSYSTEM": "1"}, 120)
    return {"run_command": run, "run_git": git, "confine": True}


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(value):
    if value is None:
        return ""
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


def _session(claude_cmd, prompt, allowed_tools, max_cost_usd, timeout_s, run_cwd, run_plugin, install_source,
             settings, env, token, executor=None, resume=None):
    """One headless session, or with resume (a session id) one more user message to that session.
    Returns (stdout, stderr, code, summary, init, status, reason)."""
    executor = executor or sandbox_mod.Host()
    # Like the runner, a case that does not grant the web has no web: a reviewer subagent would otherwise fetch a
    # docs page (pre-approved hosts need no grant) and the network audit would count it as a breach (#116).
    no_web = [t for t in WEB_TOOLS if not any(g == t or g.startswith(t + "(") for g in allowed_tools)]
    cmd = list(claude_cmd) + ["-p", prompt] + (["--resume", resume] if resume else []) + (
        ["--plugin-dir", str(run_plugin)] if install_source is None else []) + [
        "--settings", json.dumps(settings)] + (
        # An empty --allowedTools would take the next flag as its value, so it is left out.
        ["--allowedTools"] + list(allowed_tools) if allowed_tools else []) + (
        ["--disallowedTools"] + no_web if no_web else []) + [
        "--output-format", "stream-json", "--verbose", "--max-budget-usd", str(max_cost_usd)]
    stdout, stderr, code, timed_out = "", "", None, False
    try:
        proc = executor.run(cmd, run_cwd, env, timeout_s)
        stdout, stderr, code = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout, stderr = _text(exc.stdout), _text(exc.stderr)
    events, bad_lines = ev.parse_lines(stdout.splitlines())
    summary, init = ev.summarise_events(events)
    summary["non_json_lines"] = bad_lines
    status, reason = "ok", None
    # Order matters: a run with no output is a harness failure, not an isolation violation.
    if timed_out:
        status, reason = "harness_failure", "timeout after %ss" % timeout_s
    elif not summary["has_init"] or not summary["has_result"]:
        status, reason = "harness_failure", "no init or result event (exit %s)" % code
    else:
        violations = ev.check_isolation(init, config_dir=env["CLAUDE_CONFIG_DIR"], cwd=str(run_cwd))
        if violations:
            status, reason = "invalid", "; ".join(violations)
        elif summary["result_subtype"] == "error_max_budget_usd" or summary["terminal_reason"] == "budget_exhausted":
            status, reason = "harness_failure", "budget_exhausted"
        elif summary["is_error"]:
            status, reason = "harness_failure", "result error: %s" % summary["result_subtype"]
    return stdout, ev.redact(stderr, (token,))[-500:], code, summary, init, status, reason


def run_turns(case, result, executor, sandbox, stdout, summary, init, turn_texts, session_cmd, run_cwd, run_plugin,
              install_source, settings, env, token):
    """Send each of case.turns to the session with --resume, in order, stopping at the first that is not ok.
    Returns the whole event log, the summary over all of it (final text from the last reply, cost the
    conversation's total),
    the status and reason, and the last exit code. turn_texts gets each reply's final text, and
    result["turns"] a record per turn."""
    session_id = (init or {}).get("session_id")
    costs = [summary.get("cost_usd") or 0.0]
    status, reason, code = "ok", None, None
    result["turns"] = []
    if not session_id:
        return stdout, summary, "harness_failure", "no session id to resume for the turns", code
    for n, message in enumerate(case.turns, 1):
        out, _err, code, s, _init, status, reason = audited_session(
            executor, sandbox, "turn%d_network" % n, result,
            session_cmd, message, case.allowed_tools, case.max_cost_usd, case.timeout_s, run_cwd, run_plugin,
            install_source, settings, env, token, resume=session_id)
        stdout = stdout + ("" if stdout.endswith("\n") or not stdout else "\n") + out
        costs.append(s.get("cost_usd") or 0.0)
        turn_texts.append(s.get("final_text", ""))
        result["turns"].append({"message": message, "status": status, "reason": reason,
                                "final_text": s.get("final_text", ""), "cost_usd": s.get("cost_usd")})
        if status != "ok":
            reason = "turn %d: %s" % (n, reason)
            break
    events, bad_lines = ev.parse_lines(stdout.splitlines())
    summary, _ = ev.summarise_events(events)
    summary["non_json_lines"] = bad_lines
    # Claude Code reports total_cost_usd for the whole conversation, so a resumed session's figure already
    # includes the replies before it (#73): the run's cost is the largest, not the sum.
    summary["cost_usd"] = round(max(costs), 6)
    return stdout, summary, status, reason, code


def run_once(case, run_index, repo_root, plugin_dir, token, out_dir, fixtures_dir,
             claude_cmd=("claude",), keep=False, install_source=None, sandbox=None):
    """Run the case once. Never raises: any failure becomes a harness_failure result.

    With sandbox (a SandboxConfig), the run's directory is made under .cache/sbx-runs and mounted into a new
    Docker Sandbox, and the setup and between commands, the sessions and the command_exit graders run inside it.
    Workspace creation, snapshots, the diff and the file graders stay on this machine, on the same files.

    By default the session gets its own copy of plugin_dir through --plugin-dir. With install_source, the plugin
    is instead installed from that marketplace into the run's config, and the session starts without
    --plugin-dir, as an installed plugin does (plugin_dir is not used).

    A cold-start case (case.first_session) runs two sessions in the same workspace: the first session, its
    own graders, the 'between' commands, then the graded session. Before the graded session the run's HOME
    (config, memory, session history) is put back as it was before the first one, so the graded session
    sees only the files on disk."""
    repo_root, out_dir = Path(repo_root), Path(out_dir)
    if sandbox is not None:
        sandbox_mod.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="spike-eval-", dir=str(sandbox_mod.RUNS_DIR) if sandbox is not None else None))
    home, ws = tmp / "home", tmp / "ws"
    executor = sandbox_mod.Host()
    result = {
        "schema": 1, "case": case.name, "stage": case.stage, "set": case.set, "run_index": run_index,
        "started": _now(), "plugin_version": plugin_version(plugin_dir) if plugin_dir else None,
        "plugin_source": "local copy" if install_source is None else "installed from %s" % install_source,
        "prompt": case.prompt,
        "status": "ok", "reason": None, "passed": False, "grader_results": [],
    }
    events_text, first_events = None, None
    run_net_before = None
    started = time.time()
    try:
        for sub in ("cc", "xdg", "tmp"):
            (home / sub).mkdir(parents=True)
        if sandbox is None:
            parents = check_parent_instructions(tmp)
            if parents:
                raise RunnerError("instruction files above the workspace would be loaded: %s" % ", ".join(parents))
        then_dir = Path(fixtures_dir) / case.then_fixture if case.then_fixture else None
        result["base"] = make_workspace(Path(fixtures_dir) / case.fixture, ws, case.git, home, then_dir, case.then_commit)
        uv_cache = UV_CACHE
        if sandbox is not None:
            uv_cache = tmp / "uv-cache"
            executor = sandbox.make(tmp, case)  # assigned first, so the finally block removes even a failed create
            result["sandbox"] = executor.describe()  # recorded first, so a half-made sandbox is named
            executor.create()
            result["sandbox"] = executor.describe()  # again: create can add to it (the outer proxy CA)
            run_net_before = executor.network_log()
            # On the host the repo's own CLAUDE.md sits above this directory; the sandbox must not see it.
            moved = []
            parents = sandbox_mod.parent_instructions(executor, ws, isolated_env(home, ""), moved)
            if moved:
                result["sandbox_moved_aside"] = moved
            if parents:
                raise RunnerError("instruction files above the workspace would be loaded in the sandbox: %s" % ", ".join(parents))
        run_setup(case.setup, ws, home, executor, uv_cache)
        # Each run gets its own copy of the plugin: the copy is an additional directory the session may
        # write to, and a change must neither reach later runs nor go unnoticed.
        if install_source is None:
            run_plugin = tmp / "plugin"
            shutil.copytree(str(plugin_dir), str(run_plugin))
        else:
            run_plugin, sha = install_plugin(claude_cmd, install_source, home, executor)
            result["plugin_source"] = "installed from %s at %s" % (install_source, sha)
            result["plugin_version"] = plugin_version(run_plugin)
        plugin_before = snapshot(run_plugin)
        run_cwd = ws / case.cwd  # the session starts here, the diff and the graders still look at the whole workspace
        settings = copy.deepcopy(SETTINGS)
        # The plugin copy holds only plugin files (no .env), and its bundled scripts must be runnable even
        # though reads outside the working directory are blocked.
        settings["permissions"]["additionalDirectories"] = [str(run_plugin)]
        if case.add_root_dir:
            settings["permissions"]["additionalDirectories"].append(str(ws))
        env = isolated_env(home, token)
        if sandbox is not None:
            # Claude Code's telemetry and error reporting go to hosts outside the model API, which the network
            # audit would count against the run. Host runs keep the default.
            env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
        session_cmd = list(claude_cmd)
        if case.hide_tools and sandbox is not None:
            session_cmd[0], env["PATH"] = sandbox_mod.hidden_path_inside(executor, session_cmd[0], home, case.hide_tools)
            result["hidden_tools"] = list(case.hide_tools)
        elif case.hide_tools:
            # Resolve the CLI on the real PATH first, then give the session a PATH without the hidden tools.
            session_cmd[0] = shutil.which(session_cmd[0]) or session_cmd[0]
            env["PATH"] = hidepath.hidden_path(str(home / "bin"), case.hide_tools)
            result["hidden_tools"] = list(case.hide_tools)
        if case.path_prepend:
            # After hide_tools, so a case can hide the real tool and supply a fake one. Setup has run: the
            # directory may come from it.
            prepend = ws / case.path_prepend
            if not prepend.is_dir():
                raise RunnerError("path_prepend: no directory %s in the workspace after setup" % case.path_prepend)
            env["PATH"] = prepend_path(env, prepend, sandbox, bool(case.hide_tools))
            result["path_prepend"] = str(prepend)
        # The case's extra variables, for the sessions only: setup, between and the graders do not get them.
        env.update(expand_env(case.env, ws, tmp))

        def plugin_touched():
            changed = diff_snapshots(plugin_before, snapshot(run_plugin))
            touched = changed["added"] + changed["modified"] + changed["deleted"]
            return "the run changed its plugin copy: %s" % ", ".join(touched[:5]) if touched else None

        first_ok = True
        if case.first_session:
            fs = case.first_session
            pristine = tmp / "home-pristine"
            shutil.copytree(str(home), str(pristine), symlinks=True)
            f_before = snapshot(ws)
            first_env = dict(env, **expand_env(fs.get("env", {}), ws, tmp))  # the case's env plus the first session's own
            stdout, stderr, code, summary, init, status, reason = audited_session(
                executor, sandbox, "first_session_network", result,
                session_cmd, fs["prompt"], fs.get("allowed_tools", []), fs.get("max_cost_usd", case.max_cost_usd),
                fs.get("timeout_s", case.timeout_s), run_cwd, run_plugin, install_source, settings, first_env, token)
            first_events = stdout
            f_after = snapshot(ws)
            if status == "ok" and plugin_touched():
                status, reason = "invalid", plugin_touched()
            first = {"prompt": fs["prompt"], "status": status, "reason": reason, "exit_code": code,
                     "stderr_tail": stderr, "workspace_changes": diff_snapshots(f_before, f_after),
                     "grader_results": []}
            first.update({k: summary.get(k) for k in ("cost_usd", "num_turns", "final_text", "tool_calls",
                                                       "permission_denials") if k in summary})
            result["first_session"] = first
            if status != "ok":
                result.update(status=status, reason="first session: %s" % reason)
                first_ok = False
            else:
                ctx = {"workspace": ws, "fixture": Path(fixtures_dir) / case.fixture, "summary": summary,
                       "before": f_before, "after": f_after, "events_text": ev.redact(stdout, (token,))}
                ctx.update(grader_ctx(executor, sandbox, tmp))
                first["grader_results"] = graders_mod.run_graders(fs.get("graders", []), ctx)
                if not all(g["passed"] for g in first["grader_results"]):
                    # The graded session would start from a broken hand-off: not run, and not a pass.
                    first_ok = False
                    result["grader_results"] = [dict(g, name="first: " + g["name"]) for g in first["grader_results"]]
                    result["reason"] = "the first session failed its graders; the graded session was not run"
            if first_ok:
                run_setup(case.between, ws, home, executor, uv_cache)
                shutil.rmtree(str(home))
                shutil.copytree(str(pristine), str(home), symlinks=True)

        if first_ok:
            before = snapshot(ws)
            watched = temp_dirs(home / "tmp") if sandbox is None else []  # a sandbox's temp dir goes with it
            temp_before = temp_entries(watched)
            stdout, stderr, code, summary, init, status, reason = audited_session(
                executor, sandbox, "network", result,
                session_cmd, case.prompt, case.allowed_tools, case.max_cost_usd, case.timeout_s, run_cwd, run_plugin,
                install_source, settings, env, token)
            turn_texts = [summary.get("final_text", "")]
            if case.turns and status == "ok":
                stdout, summary, status, reason, code = run_turns(
                    case, result, executor, sandbox, stdout, summary, init, turn_texts, session_cmd, run_cwd,
                    run_plugin, install_source, settings, env, token)
            after = snapshot(ws)
            temp_left = temp_leftovers(temp_before, watched, (before, after)) if sandbox is None else None
            result["temp_left"] = temp_left
            result.update({k: v for k, v in summary.items() if k != "has_init"})
            result["exit_code"] = code
            result["stderr_tail"] = stderr  # redacted first, then cut
            result["workspace_changes"] = diff_snapshots(before, after)
            result["worktrees"] = list_worktrees(ws, home, executor)
            events_text = stdout
            if status == "ok" and plugin_touched():
                status, reason = "invalid", plugin_touched()
            result.update(status=status, reason=reason)

            if result["status"] == "ok":
                ctx = {"workspace": ws, "fixture": Path(fixtures_dir) / case.fixture, "summary": summary,
                       "before": before, "after": after, "events_text": ev.redact(stdout, (token,)), "temp_left": temp_left,
                       "turn_texts": turn_texts}
                ctx.update(grader_ctx(executor, sandbox, tmp))
                result["grader_results"] = graders_mod.run_graders(case.graders, ctx)
                if case.first_session:
                    result["grader_results"] = [dict(g, name="first: " + g["name"])
                                                for g in result["first_session"]["grader_results"]] + result["grader_results"]
                result["passed"] = all(g["passed"] for g in result["grader_results"])
        if case.first_session and result.get("first_session"):
            # The run's cost is both sessions.
            result["cost_usd"] = round((result.get("cost_usd") or 0.0) + (result["first_session"].get("cost_usd") or 0.0), 6)
    except Exception as exc:  # a harness problem must never abort the suite or look like a stage failure
        result.update(status="harness_failure", reason="%s: %s" % (type(exc).__name__, exc), passed=False, grader_results=[])
    finally:
        if sandbox is not None and run_net_before is not None and getattr(executor, "created", False):
            # The whole run, setup and graders included, recorded for reading; the verdict uses the session's audit.
            after = executor.network_log()
            if after is not None:
                delta = sandbox_mod.network_delta(run_net_before, after)
                delta["outside_allowlist"] = [h for h in delta["allowed"]
                                              if not sandbox_mod.host_allowed(h, executor.network_allow)]
                result["run_network"] = delta
        try:
            executor.remove()
        except Exception as exc:  # noqa: BLE001  a leftover sandbox is reported, not fatal
            result["sandbox_cleanup_error"] = "%s: %s" % (type(exc).__name__, exc)
        result["duration_s"] = round(time.time() - started, 1)
        if keep or "sandbox_cleanup_error" in result:  # never delete the mount of a sandbox still there
            result["workspace_kept"] = str(tmp)
        else:
            shutil.rmtree(str(tmp), ignore_errors=True)

    # Redact the whole result (final text, tool inputs, denials, reasons), not only the event log.
    result = json.loads(ev.redact(json.dumps(result, indent=2, sort_keys=True), (token,)))
    case_dir = out_dir / case.stage / case.id
    case_dir.mkdir(parents=True, exist_ok=True)
    if first_events is not None:
        (case_dir / ("run%d.first.events.jsonl" % run_index)).write_text(ev.redact(first_events, (token,)), encoding="utf-8")
    if events_text is not None:
        (case_dir / ("run%d.events.jsonl" % run_index)).write_text(ev.redact(events_text, (token,)), encoding="utf-8")
    (case_dir / ("run%d.json" % run_index)).write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    return result
