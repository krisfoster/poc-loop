#!/usr/bin/env python3
"""The runner of the issue-driven workflow (docs/async-workflow/spec.md, section 9; decisions D17 to D42).

It polls the repository's issues through scripts/gh_issue.py, picks one transition with queue.py, and runs the
matching skill in a fresh clone inside a Docker Sandbox with `claude -p`. The session holds no GitHub credential:
the runner fetches the issue into an inbox file before the session and applies the skill's outbox afterwards, pushes
only `feature/*` branches, and opens the pull request. Caps and allowlists come from spec/workflow.yml on the
default branch, read through a bare control clone, never from the clone the session can write to.

  runner.py --repo owner/name [--home DIR] [--once SKILL [N]] [--unsandboxed-ok] [--audit-network] [--probe]

Standard library only. Exit 0 when the loop ends (or --once finishes), 2 on a refused start.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))
sys.path.insert(0, HERE)
import gh_issue  # noqa: E402
import phase as phase_mod  # noqa: E402
import queue as queue_mod  # noqa: E402
from spec_lint import read_config  # noqa: E402

PLUGIN_DIRS = (".claude-plugin", "agents", "skills", "hooks", "scripts", "constitutions", "architecture", "templates", "runner")
SBX_AGENT = "claude"
SBX_PATH = "/home/agent/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
PROXY_VARS = ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "NO_PROXY", "no_proxy", "NODE_USE_ENV_PROXY",
              "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE")
ADR_FILE = re.compile(r"^(\d{4})-(.+\.md)$")
CANARY_HOST = "spike-loop-canary.invalid"
KIT = os.path.join(HERE, "spike-loop-session")
# Hosts the claude agent kit reaches on its own account (the model provider, the sandbox-local MCP gateway and the
# provider's platform host), which a default-deny policy allows through the agent kit's own rules. The network audit
# accepts them beside the kit's allowlist; P6 on 2026-12-06 saw mcp-proxy.anthropic.com and mcp-gateway.docker.internal,
# and a 22-minute implement session on 2026-12-07 reached platform.claude.com:443 (findings.md, #132). That one is
# named exactly: a wider "*.claude.com" would pass hosts nobody has looked at.
AGENT_HOSTS = ("*.anthropic.com", "*.docker.internal", "platform.claude.com")
BASE_TOOLS = ["Read", "Edit", "Write", "Glob", "Grep", "Agent", "Bash(cd *)", "Bash(git *)", "Bash(date *)", "Bash(mktemp *)",
              "Bash(timeout *)", "Bash(sh *)", "Bash(python3 *)", "Bash(chmod *)", "Bash(command *)"]
UNATTENDED = ("refine", "implement", "audit", "deps")
# The sandbox allows the model API and the kit's hosts only. The reviewer agents declare these two tools, and a
# docs host such as flask.palletsprojects.com is pre-approved even under dontAsk, so only a denial keeps a
# reviewer off the web. The flag binds subagents (#116).
WEB_TOOLS = ["WebFetch", "WebSearch"]


HOST_CHECK_TREES = ("plugins/spike-loop/runner/", "plugins/spike-loop/scripts/")
HOST_CHECKS_SECTION = (
    "## Host checks before merge\n\n"
    "This change touches the runner or a script. The session's gate skips tests whose tool is missing in the sandbox, "
    "so run these on the host, one after the other, before merging:\n\n"
    "1. `./verify.sh`\n"
    "2. `tools/test-py39.sh`\n"
)
# The gitleaks config the runner owns (ADR 0003): the default rules and no allowlist.
GITLEAKS_CONFIG = "[extend]\nuseDefault = true\n"


class Refused(RuntimeError):
    pass


def inline_code(text: str, limit: int) -> str:
    """`text` for a comment as inline code: backticks and control characters removed, cut to `limit` characters."""
    clean = "".join(c for c in text if c != "`" and c.isprintable())
    return "`%s`" % clean[:limit]


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")
    return s[:40].strip("-") or "feature"


def branch_for(number: int, title: str) -> str:
    return "feature/%d-%s" % (number, slug(title))


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class Runner:
    def __init__(self, a: argparse.Namespace) -> None:
        self.a = a
        self.gh = gh_issue.Gh(a.repo)
        self.repo = self.gh.repo
        owner, name = self.repo.split("/", 1)
        self.home = a.home or os.environ.get("SPIKE_LOOP_HOME") or os.path.join(
            os.path.expanduser("~"), ".local", "share", "spike-loop", owner, name)
        self.remote = a.remote or "https://github.com/%s.git" % self.repo
        self.control = os.path.join(self.home, "control.git")
        self.config_path = os.path.join(self.home, "config.yml")
        self.log_path = os.path.join(self.home, "runs.log")
        self.empty_hooks = os.path.join(self.home, "empty-hooks")
        self.gitleaks_config = os.path.join(self.home, "gitleaks.toml")
        self.cfg: Dict[str, object] = {}
        self.token = os.environ.get("GH_TOKEN", "")
        self.claude = a.claude.split() if a.claude else ["claude"]
        self.sbx = a.sbx.split() if a.sbx else ["sbx"]
        self.plugin = a.plugin_dir or PLUGIN

    # ----- start -----

    def git_env(self) -> Dict[str, str]:
        """git in the control clone: no hooks, no fsmonitor, no user config, the token through a helper (D42)."""
        env = {"PATH": os.environ.get("PATH", ""), "HOME": self.home, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CONFIG_GLOBAL": os.path.join(self.home, "gitconfig"), "GIT_TERMINAL_PROMPT": "0",
               "SPIKE_GH_TOKEN_FOR_GIT": self.token}
        return env

    def git(self, *args: str, cwd: Optional[str] = None, check: bool = True) -> subprocess.CompletedProcess:
        helper = "!f() { echo username=x-access-token; echo \"password=$SPIKE_GH_TOKEN_FOR_GIT\"; }; f"
        cmd = ["git", "-c", "core.hooksPath=%s" % self.empty_hooks, "-c", "core.fsmonitor=false",
               "-c", "credential.helper=", "-c", "credential.helper=%s" % helper, "-c", "commit.gpgsign=false"] + list(args)
        r = subprocess.run(cmd, cwd=cwd or self.home, env=self.git_env(), capture_output=True, text=True, timeout=600)
        if check and r.returncode != 0:
            raise RuntimeError("git %s failed: %s" % (" ".join(args[:2]), (r.stderr or r.stdout).strip()[-300:]))
        return r

    def start(self) -> None:
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(self.empty_hooks, exist_ok=True)
        gitconfig = os.path.join(self.home, "gitconfig")
        if not os.path.exists(gitconfig):
            open(gitconfig, "w").close()
        lock = os.path.join(self.home, "runner.lock")
        if os.path.exists(lock):
            try:
                pid = int(open(lock).read().strip() or "0")
            except ValueError:
                pid = 0
            if pid and pid_alive(pid):
                raise Refused("another runner (pid %d) holds %s" % (pid, lock))
        with open(lock, "w") as f:
            f.write(str(os.getpid()))
        if not shutil.which("gitleaks"):
            raise Refused("gitleaks is required (the helper refuses a comment with a secret only when it is installed)")
        # The config the branch scan uses (ADR 0003): written by the runner on every start, never read from a branch.
        with open(self.gitleaks_config, "w", encoding="utf-8") as f:
            f.write(GITLEAKS_CONFIG)
        if not self.a.unsandboxed_ok:
            if not shutil.which(self.sbx[0]):
                raise Refused("sbx is not installed; pass --unsandboxed-ok to run sessions on this machine")
            enforced = self.network_enforced()
            if enforced is False and not self.a.audit_network:
                raise Refused("the sbx network policy allows hosts no rule names; make it default-deny or pass --audit-network")
        if self.a.probe:
            # The P6 probe needs the sandbox, not the repository: no token, no control clone, no caps (issue #90).
            if self.a.unsandboxed_ok:
                raise Refused("the probe is a test of the sandbox: drop --unsandboxed-ok")
            return
        if not self.token:
            r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=60)
            self.token = r.stdout.strip() if r.returncode == 0 else ""
        if not self.token:
            raise Refused("no GitHub token: set GH_TOKEN (through op run) or sign in with gh")
        if not os.path.isdir(self.control):
            self.git("clone", "--bare", "--quiet", self.remote, self.control)
        self.refresh()

    def branch_name(self, name: object) -> str:
        """A branch name from the config or the arguments, refused unless git accepts it (R.5 G12: a name starting
        with `-` would be read as an option by `git show`)."""
        text = str(name or "")
        if not text or text.startswith("-") or self.git("check-ref-format", "--branch", text, cwd=self.control, check=False).returncode != 0:
            raise Refused("default_branch %r is not a valid branch name" % text)
        return text

    def refresh(self) -> None:
        self.git("fetch", "--quiet", "--prune", "origin", "+refs/heads/*:refs/heads/*", cwd=self.control)
        default = self.branch_name(self.cfg.get("default_branch") or self.a.default_branch or "main")
        r = self.git("show", "%s:spec/workflow.yml" % default, cwd=self.control, check=False)
        if r.returncode != 0:
            raise Refused("spec/workflow.yml is not on %s: run /spike-loop:setup and merge it" % default)
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write(r.stdout)
        self.cfg = read_config(self.config_path)
        for key in ("max_budget_usd_per_session", "max_budget_usd_per_feature"):
            try:
                float(str(self.cfg.get(key)))
            except (TypeError, ValueError):
                raise Refused("%s is unset in spec/workflow.yml; set both dollar caps before running unattended" % key)
        self.branch_name(self.cfg.get("default_branch") or default)
        # The phase guide on the default branch (docs/async-workflow/orchestrators.md, section 3): the runner works
        # only on a wired project, and the markers it reads are the branch's, never a checkout's. A reopened design
        # keeps `next: queue` when the rest is wired, and the runner keeps going (D49).
        phase, nxt, because = phase_mod.evaluate(lambda rel: self.show(default, rel), self.repo_labels())
        if nxt != "queue":
            raise Refused("the default branch %s is not wired for the workflow (phase %s): %s. Next: %s" % (default, phase, because, nxt))

    def show(self, branch: str, rel: str) -> Optional[str]:
        r = self.git("show", "%s:%s" % (branch, rel), cwd=self.control, check=False)
        return r.stdout if r.returncode == 0 else None

    def repo_labels(self) -> Optional[List[str]]:
        """[state label] when the repository has it, [] when GitHub says it does not exist, None when that could
        not be checked (R.5 G9: one label looked up by name, never a page of the label list)."""
        try:
            data = self.gh.api(self.gh.path("labels/%s" % phase_mod.STATE_LABEL))
        except gh_issue.GhError as exc:
            return [] if "404" in str(exc) else None
        if isinstance(data, dict) and data.get("name") == phase_mod.STATE_LABEL:
            return [phase_mod.STATE_LABEL]
        return None

    def network_enforced(self) -> Optional[bool]:
        try:
            r = subprocess.run(self.sbx + ["policy", "check", "network", "--json", CANARY_HOST], capture_output=True,
                               text=True, timeout=60)
            return not json.loads(r.stdout)["allowed"]
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            return None

    def stop(self) -> None:
        lock = os.path.join(self.home, "runner.lock")
        try:
            if open(lock).read().strip() == str(os.getpid()):
                os.remove(lock)
        except OSError:
            pass

    # ----- the loop -----

    def loop(self) -> int:
        loops = 0
        while True:
            try:
                self.refresh()
            except Refused as exc:
                print("runner stopped: %s" % exc, flush=True)
                return 2
            issues = gh_issue.search(self.gh, [], False, None, True)
            closed = gh_issue.search_closed(self.gh)
            notes = queue_mod.cleanup_merged(self.gh, closed, False)
            notes += queue_mod.housekeeping(self.gh, issues, self.cfg, self.log_path, False)
            picked, more = queue_mod.candidates(self.gh, issues, False)
            pick = queue_mod.decide(self.cfg, self.log_path, picked)
            for line in notes + more:
                print(line, flush=True)
            print(pick, flush=True)
            if pick.startswith("next: ") and pick != "next: idle":
                parts = pick.split()[1:]
                self.transition(parts[0], int(parts[1]) if len(parts) > 1 else None)
            loops += 1
            if self.a.max_loops and loops >= self.a.max_loops:
                return 0
            time.sleep(queue_mod.config_number(self.cfg, "poll_seconds", 300))

    def log(self, entry: Dict[str, object]) -> None:
        entry = dict(entry, at=now_iso())
        queue_mod.append_log(self.log_path, entry)

    def blocked(self, number: Optional[int], why: str, output: str = "") -> None:
        if number is None:
            print("blocked (no issue): %s" % why, flush=True)
            return
        text = "Blocked by the runner: %s" % why
        if output:
            tail = "\n".join(output.strip().splitlines()[-20:])
            text += "\n\nLast lines of the session:\n\n```\n%s\n```" % tail
        try:
            gh_issue.set_state(self.gh, number, "state:blocked")
            gh_issue.post_comment(self.gh, number, text)
        except gh_issue.GhError as exc:
            print("could not block #%d: %s" % (number, exc), flush=True)

    # ----- one transition -----

    def transition(self, skill: str, number: Optional[int]) -> None:
        if skill not in UNATTENDED:
            print("unknown transition %s" % skill, flush=True)
            return
        claimed = False
        if number is not None:
            if not gh_issue.claim(self.gh, number, str(self.cfg.get("runner_id") or "spike-loop")):
                self.log({"kind": "run", "issue": number, "skill": skill, "cost": 0, "result": "lost", "ok": False})
                return
            claimed = True
        run_id = "%s-%s-%s" % (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"), skill, number or "none")
        run_dir = os.path.join(self.home, "runs", run_id)
        os.makedirs(run_dir)
        cost: Optional[float] = None
        result_line = ""
        ok = False
        keep = True
        try:
            inbox, title = self.make_inbox(skill, number, run_dir)
            clone = self.make_clone(skill, number, title, run_dir)
            plugin = self.copy_plugin(run_dir)
            outbox = os.path.join(run_dir, "outbox")
            os.makedirs(outbox)
            rc, output, cost, subtype = self.session(skill, number, inbox, outbox, clone, plugin, run_dir)
            result_line = self.result_line(outbox, output)
            if rc != 0 or not result_line:
                why = "the session ended without a result (exit %d%s)" % (rc, ", %s" % subtype if subtype else "")
                self.blocked(number, why, output)
            else:
                self.deliver(skill, number, outbox, clone, result_line)
                ok = True
                keep = False
        except gh_issue.Untrusted as exc:
            self.blocked(number, "its body was written or edited by %s, who has no write permission on this repository. "
                                 "A maintainer checks the body, then sets the state label to resume." % exc)
            result_line = "Result: untrusted"
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            self.blocked(number, "the runner failed: %s" % str(exc)[:300])
            result_line = result_line or "Result: state:blocked"
        finally:
            if claimed and number is not None:
                try:
                    gh_issue.remove_label(self.gh, number, gh_issue.CLAIM)
                except gh_issue.GhError:
                    pass
            self.log({"kind": "run", "issue": number, "skill": skill, "cost": cost, "result": result_line, "ok": ok,
                      "run_dir": run_dir if keep else None})
            if not keep:
                shutil.rmtree(run_dir, ignore_errors=True)

    def make_inbox(self, skill: str, number: Optional[int], run_dir: str) -> Tuple[str, str]:
        path = os.path.join(run_dir, "inbox.json")
        title = ""
        if skill in ("refine", "implement") and number is not None:
            data = gh_issue.read_issue(self.gh, number)
            title = str(data.get("title") or "")
        elif skill == "deps":
            alerts = self.gh.api(self.gh.path("dependabot/alerts?state=open&per_page=100"))
            pulls = self.gh.api(self.gh.path("pulls?state=open&per_page=100"))
            pulls = pulls if isinstance(pulls, list) else []
            data = {"alerts": alerts, "dependabot_prs": [
                {"number": p.get("number"), "title": p.get("title"), "head": (p.get("head") or {}).get("ref")}
                for p in pulls if str((p.get("user") or {}).get("login", "")).startswith("dependabot")]}
        else:
            issues = gh_issue.search(self.gh, [], False, None, False)
            data = {"open_titles": [str(i.get("title")) for i in issues], "scope": ""}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        return path, title

    def make_clone(self, skill: str, number: Optional[int], title: str, run_dir: str) -> str:
        clone = os.path.join(run_dir, "clone")
        default = str(self.cfg.get("default_branch") or "main")
        self.git("clone", "--quiet", "--branch", default, self.control, clone)
        if skill == "implement" and number is not None:
            branch = branch_for(number, title)
            exists = self.git("rev-parse", "--verify", "--quiet", "refs/heads/%s" % branch, cwd=self.control, check=False)
            if exists.returncode == 0:
                self.git("fetch", "--quiet", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch), cwd=clone)
                self.git("checkout", "--quiet", "-b", branch, "origin/%s" % branch, cwd=clone)
            else:
                self.git("checkout", "--quiet", "-b", branch, "origin/%s" % default, cwd=clone)
            pending = os.path.join(self.home, "pending", str(number), "adr")
            if os.path.isdir(pending):
                dest = os.path.join(clone, "spec", "adr")
                os.makedirs(dest, exist_ok=True)
                for name in os.listdir(pending):
                    shutil.copy(os.path.join(pending, name), os.path.join(dest, name))
        return clone

    def copy_plugin(self, run_dir: str) -> str:
        dest = os.path.join(run_dir, "plugin")
        os.makedirs(dest)
        for d in PLUGIN_DIRS:
            src = os.path.join(self.plugin, d)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(dest, d), ignore=shutil.ignore_patterns("__pycache__", ".git"))
        return dest

    def allowed_tools(self) -> List[str]:
        tools = list(BASE_TOOLS)
        cmds = self.cfg.get("allowed_commands")
        for c in cmds if isinstance(cmds, list) else []:
            first = str(c).split()[0] if str(c).split() else ""
            if first and "Bash(%s *)" % first not in tools:
                tools.append("Bash(%s *)" % first)
        return tools

    def session_env(self, run_dir: str) -> Dict[str, str]:
        rid = str(self.cfg.get("runner_id") or "spike-loop")
        env = {"GIT_AUTHOR_NAME": rid, "GIT_AUTHOR_EMAIL": "%s@spike-loop.invalid" % rid,
               "GIT_COMMITTER_NAME": rid, "GIT_COMMITTER_EMAIL": "%s@spike-loop.invalid" % rid,
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.path.join(run_dir, "gitconfig"),
               "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
        open(env["GIT_CONFIG_GLOBAL"], "w").close()
        return env

    def session(self, skill: str, number: Optional[int], inbox: str, outbox: str, clone: str, plugin: str,
                run_dir: str) -> Tuple[int, str, Optional[float], str]:
        model_key = "implement_model" if skill == "implement" else "refine_model"
        model = str(self.cfg.get(model_key) or "sonnet")
        prompt = "/spike-loop:%s%s --inbox %s --outbox %s" % (skill, " %d" % number if number is not None else "", inbox, outbox)
        cmd = self.claude + ["-p", prompt, "--plugin-dir", plugin, "--add-dir", plugin, "--permission-mode", "dontAsk",
                             "--allowedTools"] + self.allowed_tools() + ["--disallowedTools"] + WEB_TOOLS + [
            "--max-turns", str(int(queue_mod.config_number(self.cfg, "max_turns", 60))),
            "--max-budget-usd", str(queue_mod.config_number(self.cfg, "max_budget_usd_per_session", 1)),
            "--output-format", "json", "--model", model]
        timeout = int(queue_mod.config_number(self.cfg, "session_timeout_minutes", 60) * 60)
        env = self.session_env(run_dir)
        if self.a.unsandboxed_ok:
            env.update({"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")})
            try:
                r = subprocess.run(cmd, cwd=clone, env=env, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
            except subprocess.TimeoutExpired as exc:
                out = (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else str(exc.stdout or "")
                return 124, out + "\n[timed out after %d s]" % timeout, None, "timeout"
            output = r.stdout + ("\n" + r.stderr if r.stderr else "")
            cost, subtype = self.parse_result(r.stdout)
            return r.returncode, output, cost, subtype
        return self.sandboxed(cmd, clone, env, run_dir, timeout, number)

    def sandboxed(self, cmd: List[str], clone: str, env: Dict[str, str], run_dir: str, timeout: int,
                  number: Optional[int]) -> Tuple[int, str, Optional[float], str]:
        name = "spike-loop-%s" % uuid.uuid4().hex[:12]
        env = dict(env, PATH=SBX_PATH, HOME="/home/agent")
        create = self.sbx + ["create", "--name", name, "--skills", "off", "--static-mcp", "none", "--no-progress",
                             "--kit", KIT, SBX_AGENT, run_dir]
        r = subprocess.run(create, capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            raise RuntimeError("sbx create failed: %s" % (r.stderr or r.stdout).strip()[-300:])
        try:
            before = self.policy_log(name)
            keep = " ".join('%s="${%s-}"' % (v, v) for v in PROXY_VARS)
            wrapped = ["sh", "-c", 'exec env -i %s "$@"' % keep, "sh"] + ["%s=%s" % kv for kv in sorted(env.items())] + cmd
            exec_cmd = self.sbx + ["exec", "-w", clone, name] + wrapped
            try:
                rr = subprocess.run(exec_cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
            except subprocess.TimeoutExpired:
                subprocess.run(self.sbx + ["stop", name], capture_output=True, text=True, timeout=120)
                return 124, "[timed out after %d s]" % timeout, None, "timeout"
            after = self.policy_log(name)
            reached = self.outside_allowlist(before, after)
            output = rr.stdout + ("\n" + rr.stderr if rr.stderr else "")
            cost, subtype = self.parse_result(rr.stdout)
            if reached:
                return 125, output + "\n[reached hosts outside the allowlist: %s]" % ", ".join(reached), cost, "network"
            return rr.returncode, output, cost, subtype
        finally:
            subprocess.run(self.sbx + ["rm", "--force", name], capture_output=True, text=True, timeout=120)

    def policy_log(self, name: str) -> Dict[str, int]:
        try:
            r = subprocess.run(self.sbx + ["policy", "log", name, "--json", "--limit", "0"], capture_output=True,
                               text=True, timeout=60)
            raw = json.loads(r.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return {}
        counts: Dict[str, int] = {}
        for e in (raw.get("allowed") or []) if isinstance(raw, dict) else []:
            counts[str(e.get("host"))] = counts.get(str(e.get("host")), 0) + int(e.get("count") or 0)
        return counts

    def outside_allowlist(self, before: Dict[str, int], after: Dict[str, int]) -> List[str]:
        allowed = kit_hosts(KIT) + list(AGENT_HOSTS)
        return sorted(h for h in after if after[h] != before.get(h, 0) and not host_allowed(h, allowed))

    @staticmethod
    def parse_result(stdout: str) -> Tuple[Optional[float], str]:
        obj: Optional[Dict[str, object]] = None
        text = stdout.strip()
        try:
            parsed = json.loads(text)
            obj = parsed if isinstance(parsed, dict) else None
        except ValueError:
            for line in reversed(text.splitlines()):
                try:
                    cand = json.loads(line)
                except ValueError:
                    continue
                if isinstance(cand, dict) and cand.get("type") == "result":
                    obj = cand
                    break
        if obj is None:
            return None, ""
        cost = obj.get("total_cost_usd")
        return (float(str(cost)) if isinstance(cost, (int, float)) else None), str(obj.get("subtype") or "")

    @staticmethod
    def result_line(outbox: str, output: str) -> str:
        path = os.path.join(outbox, "result")
        if os.path.isfile(path):
            first = open(path, encoding="utf-8").read().strip().splitlines()
            if first and first[0].startswith("Result:"):
                return first[0].strip()
        m = re.search(r"^Result: \S+", output, re.M)
        return m.group(0).strip() if m else ""

    def adr_numbers_in_use(self, number: int) -> set:
        """ADR numbers a new ADR must not take: those on the default branch and on every feature branch in the control
        clone, and those waiting in another issue's pending folder. A session sees only the default branch, so two
        issues refined before either is implemented both reach for the same number (#133)."""
        taken: set = set()
        default = str(self.cfg.get("default_branch") or "main")
        refs = [default]
        listed = self.git("for-each-ref", "--format=%(refname:short)", "refs/heads/feature/", cwd=self.control, check=False)
        refs += [r for r in listed.stdout.split() if r]
        for ref in refs:
            r = self.git("ls-tree", "--name-only", "%s:spec/adr" % ref, cwd=self.control, check=False)
            for name in r.stdout.split() if r.returncode == 0 else []:
                m = ADR_FILE.match(name)
                if m:
                    taken.add(int(m.group(1)))
        base = os.path.join(self.home, "pending")
        for other in os.listdir(base) if os.path.isdir(base) else []:
            if other == str(number):
                continue
            folder = os.path.join(base, other, "adr")
            for name in os.listdir(folder) if os.path.isdir(folder) else []:
                m = ADR_FILE.match(name)
                if m:
                    taken.add(int(m.group(1)))
        return taken

    def renumber_adrs(self, number: int, outbox: str) -> List[str]:
        """Give the ADRs a refine run wrote numbers no other issue holds, and carry the new numbers into the body, the
        comment and the other ADRs. A name this issue already has pending (a later round rewriting the same decision)
        keeps its number. Returns one line for each ADR renumbered."""
        folder = os.path.join(outbox, "adr")
        names = sorted(n for n in os.listdir(folder) if ADR_FILE.match(n))
        own = os.path.join(self.home, "pending", str(number), "adr")
        own_by_slug = {ADR_FILE.match(n).group(2): n for n in os.listdir(own)} if os.path.isdir(own) else {}  # type: ignore[union-attr]
        taken = self.adr_numbers_in_use(number)
        written = {ADR_FILE.match(n).group(2) for n in names}  # type: ignore[union-attr]
        taken |= {int(ADR_FILE.match(n).group(1)) for s, n in own_by_slug.items() if s not in written}  # type: ignore[union-attr]
        assigned: set = set()
        renamed: Dict[str, str] = {}
        for name in names:
            m = ADR_FILE.match(name)
            assert m
            old, slug = int(m.group(1)), m.group(2)
            if slug in own_by_slug:
                new = int(ADR_FILE.match(own_by_slug[slug]).group(1))  # type: ignore[union-attr]
            elif old in taken or old in assigned:
                new = max(taken | assigned | {old}) + 1
            else:
                new = old
            assigned.add(new)
            if new != old:
                renamed[name] = "%04d-%s" % (new, slug)
        if not renamed:
            return []
        numbers = {int(ADR_FILE.match(a).group(1)): int(ADR_FILE.match(b).group(1)) for a, b in renamed.items()}  # type: ignore[union-attr]
        stems = {a[:-3]: b[:-3] for a, b in renamed.items()}
        targets = [os.path.join(outbox, f) for f in ("body.md", "comment.md")] + [os.path.join(folder, n) for n in names]
        for path in targets:
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8") as f:
                text = f.read()
            new_text = re.sub("|".join(re.escape(k) for k in stems), lambda mo: stems[mo.group(0)], text)
            new_text = re.sub(r"\b(ADR[ -]?)(\d{4})\b", lambda mo: mo.group(1) + "%04d" % numbers.get(int(mo.group(2)), int(mo.group(2))), new_text)
            if new_text != text:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(new_text)
        for old_name, new_name in renamed.items():
            os.rename(os.path.join(folder, old_name), os.path.join(folder, new_name))
        return ["renumbered ADR %s to %s" % (a[:4], b[:4]) for a, b in sorted(renamed.items())]

    def deliver(self, skill: str, number: Optional[int], outbox: str, clone: str, result_line: str) -> None:
        if skill == "refine" and number is not None and os.path.isdir(os.path.join(outbox, "adr")):
            for line in self.renumber_adrs(number, outbox):
                print(line, flush=True)
        for line in gh_issue.apply_outbox(self.gh, outbox):
            print(line, flush=True)
        if skill == "refine" and number is not None and os.path.isdir(os.path.join(outbox, "adr")):
            dest = os.path.join(self.home, "pending", str(number), "adr")
            os.makedirs(dest, exist_ok=True)
            for name in os.listdir(os.path.join(outbox, "adr")):
                shutil.copy(os.path.join(outbox, "adr", name), os.path.join(dest, name))
        if skill == "implement" and number is not None and os.path.isfile(os.path.join(outbox, "pr.md")) \
                and not os.path.isfile(os.path.join(outbox, "state")):
            self.publish(number, outbox, clone)
            pending = os.path.join(self.home, "pending", str(number))
            shutil.rmtree(pending, ignore_errors=True)
        elif skill == "implement" and number is not None and self.outbox_state(outbox) == "state:blocked":
            self.push_blocked(number, outbox, clone)

    @staticmethod
    def outbox_state(outbox: str) -> str:
        try:
            with open(os.path.join(outbox, "state"), encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            return ""

    def not_pushed(self, number: int, reason: str) -> None:
        """The skill's comment says the branch holds the work, and `deliver` has already applied it: say it was not
        pushed. Plain text, no session text, no state change (#167)."""
        print("not pushing the branch of #%d: %s" % (number, reason), flush=True)
        try:
            gh_issue.post_comment(self.gh, number, "The runner did not push this run's branch, so the work so far is not on "
                                                   "GitHub (reason: %s)." % reason)
        except gh_issue.GhError as exc:
            print("could not post the not-pushed notice on #%d: %s" % (number, exc), flush=True)

    def scan_branch(self, log_range: str) -> Tuple[str, List[Tuple[str, str]]]:
        """gitleaks over `log_range` in the control clone with the runner's own config, never in the session's clone.
        Returns ("clean" | "findings" | "error", [(rule, file)]); an error names its cause in the first pair's rule."""
        report_dir = tempfile.mkdtemp(prefix="gitleaks-")
        report = os.path.join(report_dir, "report.json")
        env = {k: v for k, v in os.environ.items() if k != "GH_TOKEN"}
        env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.path.join(self.home, "gitconfig")})
        cmd = ["gitleaks", "git", "--log-opts", log_range, "--config", self.gitleaks_config, "--exit-code", "2",
               "--report-format", "json", "--report-path", report, "--redact", "--no-banner",
               "--ignore-gitleaks-allow", "."]
        try:
            try:
                r = subprocess.run(cmd, cwd=self.control, env=env, capture_output=True, text=True, timeout=600)
            except (OSError, subprocess.SubprocessError) as exc:
                return "error", [("gitleaks could not run: %s" % str(exc)[:100], "")]
            if r.returncode == 0:
                return "clean", []
            if r.returncode != 2:
                return "error", [("gitleaks exited %d" % r.returncode, "")]
            try:
                with open(report, encoding="utf-8") as f:
                    data = json.load(f)
                found = [(str(d.get("RuleID", "")), str(d.get("File", ""))) for d in data]
            except (OSError, ValueError, AttributeError):
                return "error", [("the gitleaks report was unreadable", "")]
            return "findings", found
        finally:
            shutil.rmtree(report_dir, ignore_errors=True)

    def push_blocked(self, number: int, outbox: str, clone: str) -> None:
        """A blocked implement run keeps its commits: push the feature branch (no pull request, no state change) when it
        has commits beyond the default branch and a scan of them in the control clone finds no secret (#167)."""
        try:
            with open(os.path.join(outbox, "branch"), encoding="utf-8") as f:
                branch = f.read().strip()
        except OSError:
            return
        if not branch:
            return
        if not re.fullmatch(r"feature/%d-[a-z0-9-]+" % number, branch):
            self.not_pushed(number, "the branch name is not this issue's feature branch")
            return
        default = str(self.cfg.get("default_branch") or "main")
        try:
            self.git("fetch", "--quiet", clone, "+refs/heads/%s:refs/heads/%s" % (branch, branch), cwd=self.control)
            log_range = "refs/heads/%s..refs/heads/%s" % (default, branch)
            count = self.git("rev-list", "--count", log_range, cwd=self.control).stdout.strip()
        except RuntimeError as exc:
            print("could not read the branch of #%d: %s" % (number, exc), flush=True)
            self.not_pushed(number, "the push failed")
            return
        if count == "0":
            return
        verdict, found = self.scan_branch(log_range)
        if verdict == "error":
            print("gitleaks failed on the branch of #%d: %s" % (number, found[0][0]), flush=True)
            self.not_pushed(number, "the secret scan could not run")
            return
        if verdict == "findings":
            lines = []
            for rule, name in found[:5]:
                lines.append("- rule %s in %s" % (inline_code(rule, 80), inline_code(name, 200)))
            print("not pushing the branch of #%d: gitleaks found %d possible secret(s)" % (number, len(found)), flush=True)
            try:
                gh_issue.post_comment(self.gh, number, "The runner did not push this run's branch: the secret scan found %d "
                                                       "possible secret(s) in its commits (the secret is not shown).\n\n%s"
                                      % (len(found), "\n".join(lines)))
            except gh_issue.GhError as exc:
                print("could not post the refusal on #%d: %s" % (number, exc), flush=True)
            return
        try:
            self.git("push", "--quiet", "origin", "refs/heads/%s:refs/heads/%s" % (branch, branch), cwd=self.control)
        except RuntimeError as exc:
            print("push of the blocked branch of #%d failed: %s" % (number, exc), flush=True)
            self.not_pushed(number, "the push failed")
            return
        print("pushed %s for the blocked run of #%d" % (branch, number), flush=True)

    def publish(self, number: int, outbox: str, clone: str) -> None:
        branch = open(os.path.join(outbox, "branch"), encoding="utf-8").read().strip()
        if not re.fullmatch(r"feature/%d-[a-z0-9-]+" % number, branch):
            raise RuntimeError("refusing to push %r: not this issue's feature branch" % branch)
        pr_text = open(os.path.join(outbox, "pr.md"), encoding="utf-8").read()
        title, _, body = pr_text.partition("\n")
        if not re.search(r"\bFixes #%d\b" % number, body):
            raise RuntimeError("the PR body does not say Fixes #%d" % number)
        self.git("fetch", "--quiet", clone, "+refs/heads/%s:refs/heads/%s" % (branch, branch), cwd=self.control)
        default = str(self.cfg.get("default_branch") or "main")
        diff = self.git("diff", "--name-only", "--no-renames", "-z", "refs/heads/%s...refs/heads/%s" % (default, branch),
                        cwd=self.control)
        if any(name.startswith(HOST_CHECK_TREES) for name in diff.stdout.split("\0")):
            body = body.rstrip("\n") + "\n\n" + HOST_CHECKS_SECTION
        self.git("push", "--quiet", "origin", "refs/heads/%s:refs/heads/%s" % (branch, branch), cwd=self.control)
        data = self.gh.api(self.gh.path("pulls"), "POST", {"title": title.strip(), "head": branch, "base": default, "body": body})
        if not isinstance(data, dict) or "number" not in data:
            raise RuntimeError("creating the pull request gave no number")
        gh_issue.set_state(self.gh, number, "state:pr-open")
        print("opened pull request #%s for #%d" % (data["number"], number), flush=True)

    # ----- probe (P6) -----

    def probe(self) -> int:
        """P6 (docs/async-workflow/plan.md, issue #90): the sandboxed session shape. Three facts, each printed on its
        own `probe:` line: a command inside the sandbox can write to the mounted run directory and the file lands
        on the host; the session's environment holds no credential-like variable; a help call through the plugin
        exits 0 without reaching a host outside the kit's allowlist. Exit 0 only when all three hold."""
        run_dir = os.path.join(self.home, "runs", "probe-%s" % uuid.uuid4().hex[:8])
        outbox = os.path.join(run_dir, "outbox")
        os.makedirs(outbox)
        plugin = self.copy_plugin(run_dir)
        clone = os.path.join(run_dir, "clone")
        os.makedirs(clone)
        subprocess.run(["git", "init", "-q", clone], check=True)
        env = self.session_env(run_dir)
        failures: List[str] = []
        # 1. the mount is writable from inside and the environment is what the wrapper allows
        env_file = os.path.join(outbox, "env.txt")
        rc1, out1, _, _ = self.sandboxed(["sh", "-c", "env | sort > '%s'" % env_file], clone, env, run_dir, 120, None)
        names: List[str] = []
        if os.path.isfile(env_file):
            names = [l.split("=", 1)[0] for l in open(env_file, encoding="utf-8", errors="replace") if "=" in l]
        print("probe: write to the mounted run directory from inside: %s (exec exit %d, %d variables seen)"
              % ("landed on the host" if names else "did not land on the host", rc1, len(names)))
        if not names:
            failures.append("the environment file did not land on the host")
        leaked = sorted(n for n in names if "TOKEN" in n.upper() or "SECRET" in n.upper() or "PASSWORD" in n.upper()
                        or "API_KEY" in n.upper() or n.startswith("GH_") or n.startswith("GITHUB_"))
        print("probe: credential-like variables inside the session: %s" % (", ".join(leaked) if leaked else "none"))
        if leaked:
            failures.append("credential-like variables inside the session: %s" % ", ".join(leaked))
        # 2. a help call through the plugin, under the network allowlist
        cmd = self.claude + ["-p", "/spike-loop:poc-help verify", "--plugin-dir", plugin, "--add-dir", plugin,
                             "--permission-mode", "dontAsk", "--max-turns", "4", "--output-format", "json"]
        rc2, output, cost, subtype = self.sandboxed(cmd, clone, env, run_dir, 600, None)
        print("probe: help call exit %d, cost %s, subtype %r" % (rc2, cost, subtype))
        m = re.search(r"\[reached hosts outside the allowlist: ([^\]]*)\]", output)
        print("probe: hosts outside the allowlist: %s" % (m.group(1) if m else "none"))
        if rc2 != 0:
            failures.append("the help call exited %d (%s)" % (rc2, subtype or "no subtype"))
        print("probe: last lines of the help call:")
        print("\n".join(output.strip().splitlines()[-6:]))
        print("probe: %s" % ("pass" if not failures else "fail: " + "; ".join(failures)))
        shutil.rmtree(run_dir, ignore_errors=True)
        return 0 if not failures else 1


def kit_hosts(kit_dir: str) -> List[str]:
    hosts: List[str] = []
    for name in sorted(os.listdir(kit_dir)) if os.path.isdir(kit_dir) else []:
        if not name.endswith(".yaml"):
            continue
        runtime = allow = None
        for line in open(os.path.join(kit_dir, name), encoding="utf-8"):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            indent = len(line) - len(line.lstrip())
            if runtime is not None and indent <= runtime:
                runtime = allow = None
            if allow is not None and indent <= allow:
                allow = None
            if s == "runtime:":
                runtime = indent
            elif runtime is not None and s == "allow:":
                allow = indent
            elif allow is not None and s.startswith("- "):
                hosts.append(s[2:].strip().strip("\"'"))
    return hosts


def host_allowed(host: str, patterns: Sequence[str]) -> bool:
    host = host.split(":")[0].lower()
    for p in patterns:
        p = p.split(":")[0].lower()
        if p == "**":
            return True
        rx = "".join(".*" if tok == "**" else "[^.]*" if tok == "*" else re.escape(tok) for tok in re.findall(r"\*\*|\*|[^*]+", p))
        if re.fullmatch(rx, host):
            return True
    return False


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="the Spike Loop workflow runner")
    ap.add_argument("--repo", help="owner/name (default: the repository of the current directory)")
    ap.add_argument("--home", help="the runner's home (default: SPIKE_LOOP_HOME or ~/.local/share/spike-loop/<owner>/<name>)")
    ap.add_argument("--remote", help="the git URL to clone and push (default: https://github.com/<owner>/<name>.git)")
    ap.add_argument("--once", nargs="+", metavar=("SKILL", "N"), help="run one transition and exit")
    ap.add_argument("--unsandboxed-ok", action="store_true", help="run sessions on this machine, without Docker Sandboxes")
    ap.add_argument("--audit-network", action="store_true", help="accept a non-default-deny sbx policy and audit the policy log")
    ap.add_argument("--probe", action="store_true", help="run the P6 probe of the sandboxed session shape and exit")
    ap.add_argument("--max-loops", type=int, default=0, help="stop after this many queue passes (tests)")
    ap.add_argument("--default-branch", default="main")
    ap.add_argument("--plugin-dir", help=argparse.SUPPRESS)
    ap.add_argument("--claude", help=argparse.SUPPRESS)
    ap.add_argument("--sbx", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    try:
        runner = Runner(a)
    except gh_issue.GhError as exc:
        print("runner: %s" % exc)
        return 2
    try:
        runner.start()
    except Refused as exc:
        print("runner refused to start: %s" % exc)
        runner.stop()
        return 2
    except (RuntimeError, gh_issue.GhError) as exc:
        print("runner: %s" % exc)
        runner.stop()
        return 2

    def on_signal(signum: int, frame: object) -> None:
        runner.stop()
        sys.exit(0)

    signal.signal(signal.SIGTERM, on_signal)
    try:
        if a.probe:
            try:
                return runner.probe()
            except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
                print("probe: fail: %s" % str(exc)[-400:])
                return 1
        if a.once:
            skill = a.once[0]
            number = int(a.once[1]) if len(a.once) > 1 else None
            runner.transition(skill, number)
            return 0
        return runner.loop()
    except KeyboardInterrupt:
        return 0
    finally:
        runner.stop()


if __name__ == "__main__":
    sys.exit(main())
