"""Tests for the workflow runner and its queue (docs/async-workflow/spec.md, Tests: Queue and Runner). No model, no
network: the GitHub CLI is tests/fake_gh.py and the session is tests/fake_workflow_claude.py.
Run: python3 -m unittest tests.test_workflow_runner
"""
import argparse
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
RUNNER = PLUGIN / "runner" / "runner.py"
QUEUE = PLUGIN / "runner" / "queue.py"
FAKE_GH = HERE / "fake_gh.py"
FAKE_CLAUDE = HERE / "fake_workflow_claude.py"
FAKE_GITLEAKS = HERE / "fake_gitleaks.py"
MARKER = "<!-- spike-loop -->"
sys.path.insert(0, str(PLUGIN / "runner"))
sys.path.insert(0, str(PLUGIN / "scripts"))
import gh_issue  # noqa: E402
import queue as queue_mod  # noqa: E402
import runner as runner_mod  # noqa: E402
from unittest import mock  # noqa: E402

CONFIG = """rounds: 3
no_progress_rounds: 2
max_turns: 60
max_budget_usd_per_session: 4
max_budget_usd_per_feature: 10
session_timeout_minutes: 60
stale_claim_hours: 24
poll_seconds: 0
deps_interval_hours: 24
audit_max_issues: 10
max_checks: 8
default_branch: main
refine_model: sonnet
implement_model: sonnet
deps_auto_merge: false
runner_id: test-runner
customer_facing_epics:
allowed_commands:
  - ./verify.sh
  - uv run
"""

# The default branch of a wired project (docs/async-workflow/orchestrators.md, section 2): the runner refuses to start
# on anything less, so every seed carries these.
WIRED_FILES = {
    "spec/PROJECT.md": "# Project\n\n## Shape\nShape agreed: 2026-12-01 10:00 | Review: no findings\n",
    "spec/DESIGN.md": "# Design\n\nDesign agreed: 2026-12-01 11:00 | Review: no findings\n",
    "spec/CONSTITUTION.md": "# Constitution\n\n## Project rules\n\nVersion: 1.0.0 | Ratified: 2026-12-01 | Last updated: 2026-12-01 | Changes: initial\n",
    ".github/ISSUE_TEMPLATE/feature.md": "## Goal\n",
}

BODY = "## Goal\nx\n\n## Scope (in and out)\nx\n\n## Acceptance\n- `./verify.sh` exits 0\n\n## Design\n- `api`\n\n## Constitution rules\nP1.1\n\n## Done when\nDone.\n\n## Questions\nnone\n\n## Rounds\n"


def issue(number, title="Add health", labels=("feature", "priority:medium"), author="kris", comments=(), events=(),
          blocked_by=(), created="2026-12-01T10:00:00Z", state="open"):
    return {"number": number, "id": number * 10, "title": title, "body": BODY, "state": state, "user": {"login": author},
            "labels": [{"name": lab} for lab in labels], "assignees": [], "comments": list(comments), "events": list(events),
            "sub_issues": [], "parent": None, "blocked_by": list(blocked_by), "editors": [], "created_at": created}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        shim = self.bin / "gh"
        shim.write_text("#!/bin/sh\nexec python3 '%s' \"$@\"\n" % FAKE_GH)
        shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
        self.state_file = self.tmp / "state.json"
        self.log_file = self.tmp / "calls.log"
        self.home = self.tmp / "home"
        self.origin = self.tmp / "origin.git"
        self.make_origin(CONFIG)

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def git(self, *args, cwd):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(args),
                              cwd=str(cwd), capture_output=True, text=True, check=True)

    def make_origin(self, config):
        work = Path(tempfile.mkdtemp(dir=str(self.tmp), prefix="seed-"))
        self.git("init", "-q", "-b", "main", cwd=work)
        (work / "spec").mkdir()
        (work / "spec" / "workflow.yml").write_text(config)
        for rel, text in WIRED_FILES.items():
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text(text)
        (work / "README.md").write_text("seed\n")
        self.git("add", "-A", cwd=work)
        self.git("commit", "-q", "-m", "seed", cwd=work)
        self.git("clone", "-q", "--bare", str(work), str(self.origin), cwd=self.tmp)

    def state(self, issues=None, **extra):
        base = {"repo": "octo/demo", "user": {"login": "kris"}, "next_id": 900,
                "permissions": {"kris": "admin", "wendy": "write", "rita": "read"},
                "issues": {str(i["number"]): i for i in (issues or [])}, "pulls": [], "alerts": [],
                "labels": [{"name": "state:refining"}, {"name": "in-progress"}]}
        base.update(extra)
        self.state_file.write_text(json.dumps(base))

    def current(self):
        return json.loads(self.state_file.read_text())

    def env(self, path_extra=(), mode="converge", token="dummy-token"):
        dirs = [str(self.bin)] + list(path_extra)
        for tool in ("python3", "git", "gitleaks"):
            where = shutil.which(tool)
            if where and os.path.dirname(where) not in dirs:
                dirs.append(os.path.dirname(where))
        env = {"PATH": os.pathsep.join(dirs), "HOME": str(self.tmp), "FAKE_GH_STATE": str(self.state_file),
               "FAKE_GH_LOG": str(self.log_file), "FAKE_WF_MODE": mode}
        if token:
            env["GH_TOKEN"] = token
        return env

    def run_runner(self, *args, mode="converge", env=None, timeout=120):
        cmd = [sys.executable, str(RUNNER), "--repo", "octo/demo", "--home", str(self.home), "--remote", str(self.origin),
               "--unsandboxed-ok", "--claude", "%s %s --mode %s" % (sys.executable, FAKE_CLAUDE, mode), "--plugin-dir", str(PLUGIN)] + list(args)
        r = subprocess.run(cmd, cwd=str(self.tmp), env=env or self.env(mode=mode), capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr

    def runs_log(self):
        p = self.home / "runs.log"
        return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []

    def seen(self):
        runs = list((self.home / "runs").glob("*/seen.json")) if (self.home / "runs").exists() else []
        return json.loads(runs[0].read_text()) if runs else None


@unittest.skipUnless(shutil.which("gitleaks"), "gitleaks not installed")
class RunnerRefusals(Base):
    def test_refuses_with_caps_unset(self):
        shutil.rmtree(str(self.origin))
        self.make_origin(CONFIG.replace("max_budget_usd_per_feature: 10", "max_budget_usd_per_feature: unset"))
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 2)
        self.assertIn("unset", out)
        self.assertEqual(self.runs_log(), [])
        self.assertFalse((self.home / "runner.lock").exists())

    def test_refuses_when_the_default_branch_is_not_wired(self):
        """The phase guide runs on the default branch's files (orchestrators.md, section 3): no template, no start."""
        shutil.rmtree(str(self.origin))
        saved = WIRED_FILES.pop(".github/ISSUE_TEMPLATE/feature.md")
        try:
            self.make_origin(CONFIG)
        finally:
            WIRED_FILES[".github/ISSUE_TEMPLATE/feature.md"] = saved
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 2)
        self.assertIn("phase designed", out)
        self.assertIn(".github/ISSUE_TEMPLATE/feature.md is missing", out)
        self.assertIn("Next: /spike-loop:setup", out)
        self.assertEqual(self.runs_log(), [])
        self.assertFalse((self.home / "runner.lock").exists())

    def test_refuses_when_the_labels_are_missing(self):
        self.state([issue(12)], labels=[])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 2)
        self.assertIn("no state:refining label", out)
        self.assertEqual(self.runs_log(), [])

    def test_a_reopened_design_on_the_default_branch_still_runs(self):
        """R.5 G1, D49: the queue keeps running while a person revises the design."""
        shutil.rmtree(str(self.origin))
        saved = WIRED_FILES["spec/DESIGN.md"]
        WIRED_FILES["spec/DESIGN.md"] = saved.replace("Design agreed: 2026-12-01 11:00 | Review: no findings",
                                                      "Design: proposed, not agreed (reopened: Interfaces)")
        try:
            self.make_origin(CONFIG)
        finally:
            WIRED_FILES["spec/DESIGN.md"] = saved
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 0, out)
        self.assertIn("next: refine 12", out)
        log = self.runs_log()
        self.assertEqual((log[-1]["issue"], log[-1]["skill"], log[-1]["ok"]), (12, "refine", True))

    def test_markers_on_another_branch_do_not_count(self):
        """The guide reads the default branch: a template that exists only on a feature branch leaves it unwired."""
        shutil.rmtree(str(self.origin))
        saved = WIRED_FILES.pop(".github/ISSUE_TEMPLATE/feature.md")
        try:
            self.make_origin(CONFIG)
        finally:
            WIRED_FILES[".github/ISSUE_TEMPLATE/feature.md"] = saved
        work = Path(tempfile.mkdtemp(dir=str(self.tmp), prefix="branch-"))
        self.git("clone", "-q", str(self.origin), str(work / "clone"), cwd=work)
        clone = work / "clone"
        self.git("checkout", "-q", "-b", "extra", cwd=clone)
        (clone / ".github" / "ISSUE_TEMPLATE").mkdir(parents=True)
        (clone / ".github" / "ISSUE_TEMPLATE" / "feature.md").write_text(saved)
        self.git("add", "-A", cwd=clone)
        self.git("commit", "-q", "-m", "template on a branch", cwd=clone)
        self.git("push", "-q", "origin", "extra", cwd=clone)
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 2)
        self.assertIn(".github/ISSUE_TEMPLATE/feature.md is missing", out)
        self.assertEqual(self.runs_log(), [])

    def test_refuses_a_default_branch_name_that_is_an_option(self):
        """R.5 G12: a name starting with `-` never reaches `git show`."""
        shutil.rmtree(str(self.origin))
        self.make_origin(CONFIG.replace("default_branch: main", "default_branch: --output=%s" % (self.tmp / "pwned")))
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 2)
        self.assertIn("not a valid branch name", out)
        self.assertFalse((self.tmp / "pwned").exists())
        self.assertEqual(self.runs_log(), [])

    def test_probe_needs_no_repository_token_or_caps_and_checks_the_session_shape(self):
        """Issue #90: `--probe` runs against the sandbox alone. The fake sbx hands the exec an environment with a
        GH_TOKEN in it, as a careless host would; the runner's wrapper must drop it."""
        fake_sbx = HERE / "fake_sbx.py"
        env = self.env(token=None)
        env["PATH"] += os.pathsep + "/usr/bin" + os.pathsep + "/bin"  # the fake sbx runs the session's `sh` and `env` here
        env.update({"FAKE_SBX_LOG": str(self.tmp / "sbx.log"), "FAKE_SBX_DEFAULT_DENY": "1"})
        cmd = [sys.executable, str(RUNNER), "--repo", "octo/demo", "--home", str(self.home), "--remote", str(self.tmp / "nowhere.git"),
               "--probe", "--sbx", "%s %s" % (sys.executable, fake_sbx),
               "--claude", "%s %s --mode converge" % (sys.executable, FAKE_CLAUDE), "--plugin-dir", str(PLUGIN)]
        r = subprocess.run(cmd, cwd=str(self.tmp), env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("probe: write to the mounted run directory from inside: landed on the host", r.stdout)
        self.assertIn("probe: credential-like variables inside the session: none", r.stdout)
        self.assertIn("probe: help call exit 0", r.stdout)
        self.assertIn("probe: hosts outside the allowlist: none", r.stdout)
        self.assertIn("probe: pass", r.stdout)
        self.assertFalse((self.home / "control.git").exists())  # no clone, no token needed
        self.assertFalse((self.home / "runner.lock").exists())
        self.assertFalse(list((self.home / "runs").glob("probe-*")))  # the run directory is removed
        calls = [json.loads(l) for l in (self.tmp / "sbx.log").read_text().splitlines()]
        self.assertEqual([c[0] for c in calls].count("create"), 2)
        self.assertEqual([c[0] for c in calls].count("rm"), 2)
        # with the unsandboxed switch the probe is meaningless and is refused
        r = subprocess.run(cmd + ["--unsandboxed-ok"], cwd=str(self.tmp), env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 2)
        self.assertIn("drop --unsandboxed-ok", r.stdout)

    def test_probe_reports_a_leaked_credential(self):
        """A wrapper that let GH_TOKEN through would fail the probe, so the probe is a real check."""
        fake_sbx = HERE / "fake_sbx.py"
        env = self.env(token=None)
        env["PATH"] += os.pathsep + "/usr/bin" + os.pathsep + "/bin"
        env.update({"FAKE_SBX_LOG": str(self.tmp / "sbx.log"), "FAKE_SBX_DEFAULT_DENY": "1"})
        broken = self.tmp / "runner_leaky.py"
        broken.write_text(RUNNER.read_text().replace("'exec env -i %s \"$@\"' % keep", "'exec env %s \"$@\"' % keep"))
        env["PYTHONPATH"] = os.pathsep.join([str(PLUGIN / "runner"), str(PLUGIN / "scripts")])  # the copy lives outside the plugin
        cmd = [sys.executable, str(broken), "--repo", "octo/demo", "--home", str(self.home), "--remote", str(self.tmp / "nowhere.git"),
               "--probe", "--sbx", "%s %s" % (sys.executable, fake_sbx),
               "--claude", "%s %s --mode converge" % (sys.executable, FAKE_CLAUDE), "--plugin-dir", str(PLUGIN)]
        r = subprocess.run(cmd, cwd=str(self.tmp), env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("probe: credential-like variables inside the session: GH_TOKEN", r.stdout)
        self.assertIn("probe: fail: credential-like variables inside the session: GH_TOKEN", r.stdout)

    def in_process_runner(self):
        a = argparse.Namespace(repo="octo/demo", home=str(self.home), remote=str(self.origin), once=None, unsandboxed_ok=True,
                               audit_network=False, probe=False, max_loops=1, default_branch="main", plugin_dir=str(PLUGIN),
                               claude=None, sbx=None)
        return runner_mod.Runner(a)

    def test_the_loop_stops_when_a_later_refresh_is_refused(self):
        """R.5 G13: the default branch stops being wired between passes."""
        r = self.in_process_runner()

        def refuse():
            raise runner_mod.Refused("the default branch main is not wired for the workflow (phase designed): x. Next: /spike-loop:setup")
        r.refresh = refuse
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = r.loop()
        self.assertEqual(rc, 2)
        self.assertIn("runner stopped: the default branch main is not wired", buf.getvalue())

    def test_repo_labels_tells_absent_from_unchecked(self):
        """R.5 G9 and G13: 404 is absent, any other failure is not checked, so a sign-in problem never unwires a project."""
        r = self.in_process_runner()
        r.gh.api = lambda *a, **k: {"name": "state:refining", "color": "ededed"}
        self.assertEqual(r.repo_labels(), ["state:refining"])

        def not_found(*a, **k):
            raise runner_mod.gh_issue.GhError("gh api failed: gh: Not Found (HTTP 404): label state:refining")
        r.gh.api = not_found
        self.assertEqual(r.repo_labels(), [])

        def boom(*a, **k):
            raise runner_mod.gh_issue.GhError("gh api failed: error connecting to api.github.com")
        r.gh.api = boom
        self.assertIsNone(r.repo_labels())
        r.gh.api = lambda *a, **k: {"name": "something-else"}
        self.assertIsNone(r.repo_labels())
        self.assertEqual(runner_mod.phase_mod.evaluate(lambda rel: WIRED_FILES.get(rel) if rel != "spec/workflow.yml" else CONFIG, None)[0], "wired")

    def test_refuses_with_a_live_lock_and_runs_after_a_dead_one(self):
        self.state([])
        self.home.mkdir(parents=True)
        (self.home / "runner.lock").write_text(str(os.getpid()))
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 2)
        self.assertIn("another runner", out)
        (self.home / "runner.lock").write_text("999999")
        (self.home / "runs.log").write_text(json.dumps({"kind": "run", "at": queue_mod.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                       "issue": None, "skill": "deps", "cost": 0.1, "result": "Result: none", "ok": True}) + "\n")
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 0, out)
        self.assertIn("next: idle", out)

    def test_refuses_without_gitleaks(self):
        self.state([])
        env = self.env()
        env["PATH"] = os.pathsep.join(d for d in env["PATH"].split(os.pathsep) if not os.path.exists(os.path.join(d, "gitleaks")))
        rc, out, _ = self.run_runner("--max-loops", "1", env=env)
        self.assertEqual(rc, 2)
        self.assertIn("gitleaks", out)

    def test_refuses_without_a_token(self):
        self.state([])
        rc, out, _ = self.run_runner("--max-loops", "1", env=self.env(token=""))
        self.assertEqual(rc, 2)
        self.assertIn("token", out)


@unittest.skipUnless(shutil.which("gitleaks"), "gitleaks not installed")
class RunnerTransitions(Base):
    def test_refine_run_end_to_end(self):
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 0, out)
        self.assertIn("next: refine 12", out)
        iss = self.current()["issues"]["12"]
        names = [lab["name"] for lab in iss["labels"]]
        self.assertIn("state:ready-to-implement", names)
        self.assertNotIn("in-progress", names)  # claimed, then released
        bodies = [c["body"] for c in iss["comments"]]
        self.assertTrue(any("Claimed by spike-loop (test-runner)" in b for b in bodies))
        self.assertTrue(all(MARKER in b for b in bodies))
        self.assertIn("refined", iss["body"])
        seen = self.seen()
        self.assertIsNone(seen)  # the run directory is deleted on success
        log = self.runs_log()
        self.assertEqual((log[-1]["issue"], log[-1]["skill"], log[-1]["cost"], log[-1]["ok"]), (12, "refine", 0.25, True))
        self.assertEqual(log[-1]["result"], "Result: state:ready-to-implement")
        self.assertTrue((self.home / "pending" / "12" / "adr" / "0001-choice.md").exists())
        self.assertEqual((self.home / "config.yml").read_text(), CONFIG)

    def test_session_environment_holds_no_token_and_runs_in_the_clone(self):
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1", mode="noresult")  # keeps the run directory
        self.assertEqual(rc, 0, out)
        seen = self.seen()
        self.assertIsNotNone(seen)
        self.assertNotIn("GH_TOKEN", seen["env_names"])
        self.assertNotIn("FAKE_GH_STATE", seen["env_names"])
        self.assertIn("GIT_AUTHOR_NAME", seen["env_names"])
        self.assertTrue(Path(seen["cwd"]).resolve().as_posix().startswith((self.home / "runs").resolve().as_posix()))
        self.assertTrue(seen["cwd"].endswith("/clone"))
        self.assertEqual(seen["branch"], "main")
        self.assertTrue(seen["inbox_exists"])
        argv = seen["argv"]
        self.assertIn("--permission-mode", argv)
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        # The reviewer agents declare the web tools and a docs host is pre-approved under dontAsk: only a
        # denial keeps a session, subagents included, off hosts the sandbox does not allow (#116).
        self.assertEqual(argv[argv.index("--disallowedTools") + 1:argv.index("--disallowedTools") + 3],
                         ["WebFetch", "WebSearch"])
        self.assertNotIn("WebFetch", argv[argv.index("--allowedTools"):argv.index("--disallowedTools")])
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "4.0")
        self.assertEqual(argv[argv.index("--max-turns") + 1], "60")
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertTrue(argv[argv.index("-p") + 1].startswith("/spike-loop:refine 12 --inbox "))

    def test_no_result_blocks_releases_and_keeps_the_run_directory(self):
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1", mode="noresult")
        self.assertEqual(rc, 0, out)
        iss = self.current()["issues"]["12"]
        names = [lab["name"] for lab in iss["labels"]]
        self.assertIn("state:blocked", names)
        self.assertNotIn("in-progress", names)
        self.assertIn("without a result", iss["comments"][-1]["body"])
        log = self.runs_log()
        self.assertFalse(log[-1]["ok"])
        self.assertTrue(log[-1]["run_dir"])

    def test_crash_blocks_with_the_output_in_a_fence(self):
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1", mode="crash")
        self.assertEqual(rc, 0, out)
        iss = self.current()["issues"]["12"]
        self.assertIn("state:blocked", [lab["name"] for lab in iss["labels"]])
        self.assertIn("exit 1", iss["comments"][-1]["body"])
        self.assertIsNone(self.runs_log()[-1]["cost"])

    def test_timeout_blocks(self):
        shutil.rmtree(str(self.origin))
        self.make_origin(CONFIG.replace("session_timeout_minutes: 60", "session_timeout_minutes: 0.03"))
        self.state([issue(12)])
        rc, out, _ = self.run_runner("--max-loops", "1", mode="sleep", timeout=180)
        self.assertEqual(rc, 0, out)
        iss = self.current()["issues"]["12"]
        self.assertIn("state:blocked", [lab["name"] for lab in iss["labels"]])
        self.assertIn("timeout", iss["comments"][-1]["body"])

    def test_implement_pushes_only_the_feature_branch_and_opens_the_pr(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:ready-to-implement"))])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 0, out)
        self.assertIn("next: implement 12", out)
        branches = subprocess.run(["git", "branch", "--list"], cwd=str(self.origin), capture_output=True, text=True).stdout
        self.assertIn("feature/12-add-health", branches)
        st = self.current()
        self.assertEqual(len(st["pulls"]), 1)
        pr = st["pulls"][0]
        self.assertEqual((pr["head"]["ref"], pr["base"]["ref"]), ("feature/12-add-health", "main"))
        self.assertIn("Fixes #12", pr["body"])
        names = [lab["name"] for lab in st["issues"]["12"]["labels"]]
        self.assertIn("state:pr-open", names)
        self.assertNotIn("in-progress", names)
        calls = [json.loads(l) for l in self.log_file.read_text().splitlines()]
        pulls_post = [c for c in calls if c["argv"][0] == "api" and c["argv"][1].endswith("/pulls") and "POST" in c["argv"]]
        # a write that sets the label, not the closed-issue query that filters on it (labels=state:pr-open, #111)
        states = [c for c in calls if "state:pr-open" in json.dumps(c) and "labels=state:pr-open" not in json.dumps(c)]
        self.assertTrue(pulls_post and states)
        self.assertLess(calls.index(pulls_post[0]), calls.index(states[0]))  # the PR exists before the state is set

    def test_implement_reuses_an_existing_branch(self):
        work = self.tmp / "w"
        self.git("clone", "-q", str(self.origin), str(work), cwd=self.tmp)
        self.git("checkout", "-q", "-b", "feature/12-add-health", cwd=work)
        (work / "earlier.txt").write_text("from a blocked run\n")
        self.git("add", "-A", cwd=work)
        self.git("commit", "-q", "-m", "earlier", cwd=work)
        self.git("push", "-q", "origin", "feature/12-add-health", cwd=work)
        self.state([issue(12, labels=("feature", "priority:high", "state:ready-to-implement"))])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 0, out)
        files = subprocess.run(["git", "ls-tree", "--name-only", "feature/12-add-health"], cwd=str(self.origin),
                               capture_output=True, text=True).stdout.split()
        self.assertIn("earlier.txt", files)
        self.assertIn("built.txt", files)

    def test_implement_blocked_pushes_nothing(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:ready-to-implement"))])
        rc, out, _ = self.run_runner("--max-loops", "1", mode="blocked")
        self.assertEqual(rc, 0, out)
        branches = subprocess.run(["git", "branch", "--list"], cwd=str(self.origin), capture_output=True, text=True).stdout
        self.assertNotIn("feature/", branches)
        st = self.current()
        self.assertEqual(st["pulls"], [])
        self.assertIn("state:blocked", [lab["name"] for lab in st["issues"]["12"]["labels"]])

    def test_a_branch_that_is_not_the_feature_branch_is_never_pushed(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:ready-to-implement"))])
        rc, out, _ = self.run_runner("--max-loops", "1", mode="badbranch")
        self.assertEqual(rc, 0, out)
        main_before = subprocess.run(["git", "rev-parse", "main"], cwd=str(self.origin), capture_output=True, text=True).stdout
        st = self.current()
        self.assertEqual(st["pulls"], [])
        self.assertIn("state:blocked", [lab["name"] for lab in st["issues"]["12"]["labels"]])
        self.assertIn("not this issue's feature branch", st["issues"]["12"]["comments"][-1]["body"])
        self.assertTrue(main_before)

    def test_caps_come_from_the_default_branch_not_the_clone(self):
        self.state([issue(12), issue(13, created="2026-12-02T10:00:00Z")])
        rc, out, _ = self.run_runner("--max-loops", "2", mode="editcaps")
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.home / "config.yml").read_text(), CONFIG)
        seen_args = [json.loads(l) for l in self.log_file.read_text().splitlines()]
        self.assertTrue(seen_args)

    def test_untrusted_body_is_blocked_without_a_session(self):
        self.state([issue(12, author="rita")])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 0, out)
        iss = self.current()["issues"]["12"]
        self.assertIn("state:blocked", [lab["name"] for lab in iss["labels"]])
        self.assertIn("rita", iss["comments"][-1]["body"])
        self.assertNotIn("in-progress", [lab["name"] for lab in iss["labels"]])
        self.assertIsNone(self.seen())
        self.assertEqual(self.runs_log()[-1]["result"], "Result: untrusted")

    def test_deps_runs_on_the_interval_and_opens_issues(self):
        self.state([], alerts=[{"number": 1, "state": "open", "security_advisory": {"severity": "high", "summary": "x"},
                                "dependency": {"manifest_path": "uv.lock", "package": {"name": "pytest"}}}])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 0, out)
        self.assertIn("next: deps", out)
        st = self.current()
        opened = [i for i in st["issues"].values() if i["title"] == "Bump something"]
        self.assertEqual(len(opened), 1)
        self.assertEqual(sorted(lab["name"] for lab in opened[0]["labels"]), ["dependencies", "priority:high"])
        log = self.runs_log()
        self.assertEqual([e["skill"] for e in log if e["kind"] == "run"], ["deps"])
        self.assertIsNone(log[-1]["issue"])
        # the next pass refines the opened issue rather than running deps again
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertIn("next: refine %d" % opened[0]["number"], out)


class RunnerBlockedPush(Base):
    """A blocked implement run keeps its commits on the feature branch (#167). The gitleaks in these tests is
    tests/fake_gitleaks.py, so they never skip: without it they fail."""
    BRANCH = "feature/12-add-health"
    RANGE = "refs/heads/main..refs/heads/feature/12-add-health"

    def setUp(self):
        super().setUp()
        self.assertTrue(FAKE_GITLEAKS.is_file(), "tests/fake_gitleaks.py is missing")
        shim = self.bin / "gitleaks"
        shim.write_text("#!/bin/sh\nexec '%s' '%s' \"$@\"\n" % (sys.executable, FAKE_GITLEAKS))
        shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
        self.gl_log = self.tmp / "gitleaks.log"
        self.state([issue(12, labels=("feature", "priority:high", "state:ready-to-implement"))])

    def run_blocked(self, mode="blockedcommit", gl="clean", **extra):
        env = self.env(mode=mode)
        env.update({"FAKE_GL_MODE": gl, "FAKE_GL_LOG": str(self.gl_log)})
        env.update(extra)
        rc, out, err = self.run_runner("--max-loops", "1", mode=mode, env=env)
        self.assertEqual(rc, 0, out + err)
        return out

    def refs(self):
        out = self.git("ls-remote", str(self.origin), cwd=self.tmp).stdout
        return {line.split("\t")[1] for line in out.splitlines()} - {"HEAD"}

    def assert_nothing_pushed(self):
        self.assertEqual(self.refs(), {"refs/heads/main"})

    def bodies(self):
        return [c["body"] for c in self.current()["issues"]["12"]["comments"]]

    def assert_blocked_and_not_blocked_again(self):
        names = [lab["name"] for lab in self.current()["issues"]["12"]["labels"]]
        self.assertIn("state:blocked", names)
        self.assertFalse([b for b in self.bodies() if "Blocked by the runner" in b])
        self.assertEqual(self.current()["pulls"], [])

    def notice(self, text):
        found = [b for b in self.bodies() if text in b]
        self.assertEqual(len(found), 1, self.bodies())
        self.assertIn(MARKER, found[0])
        return found[0]

    def scans(self):
        """The `gitleaks git` calls (the comment check, `gitleaks stdin`, is logged too and is not a scan)."""
        calls = [json.loads(l) for l in self.gl_log.read_text().splitlines()] if self.gl_log.exists() else []
        return [c for c in calls if c["argv"][:1] == ["git"]]

    def gitleaks_scan(self):
        scans = self.scans()
        self.assertEqual(len(scans), 1, scans)
        return scans[0]

    def test_blocked_pushes_the_branch_and_opens_no_pull_request(self):
        out = self.run_blocked()
        self.assertEqual(self.refs(), {"refs/heads/main", "refs/heads/" + self.BRANCH})
        files = self.git("ls-tree", "--name-only", self.BRANCH, cwd=self.origin).stdout.split()
        self.assertIn("built.txt", files)
        self.assert_blocked_and_not_blocked_again()
        self.assertIn("pushed " + self.BRANCH, out)
        self.assertFalse([b for b in self.bodies() if "did not push" in b])

    def test_blocked_no_commits_pushes_nothing(self):
        self.run_blocked(mode="blockednocommit")
        self.assert_nothing_pushed()
        self.assert_blocked_and_not_blocked_again()
        self.assertEqual(self.scans(), [])  # nothing to scan

    def test_blocked_without_a_branch_file_pushes_nothing(self):
        self.run_blocked(mode="blocked")
        self.assert_nothing_pushed()
        self.assert_blocked_and_not_blocked_again()

    def test_blocked_refused_branch(self):
        out = self.run_blocked(mode="blockedbadbranch")
        self.assert_nothing_pushed()
        self.assert_blocked_and_not_blocked_again()
        self.notice("not this issue's feature branch")
        self.assertIn("not pushing the branch of #12", out)
        self.assertEqual(self.scans(), [])

    def test_blocked_secret(self):
        name = "src/a`b\nc" + "x" * 300
        out = self.run_blocked(mode="blockedsecret", gl="findings", FAKE_GL_RULE="generic-api-key", FAKE_GL_FILE=name)
        self.assert_nothing_pushed()
        self.assert_blocked_and_not_blocked_again()
        scan = self.gitleaks_scan()
        argv = scan["argv"]
        config = argv[argv.index("--config") + 1]
        self.assertEqual(config, str(self.home / "gitleaks.toml"))
        self.assertEqual(Path(config).read_text(), "[extend]\nuseDefault = true\n")  # the defaults, no allowlist
        self.assertEqual(argv[argv.index("--log-opts") + 1], self.RANGE)
        self.assertEqual(argv[argv.index("--exit-code") + 1], "2")
        self.assertIn("--ignore-gitleaks-allow", argv)  # a `gitleaks:allow` comment in a commit must not hide a secret
        self.assertEqual(argv[argv.index("--report-format") + 1], "json")
        self.assertEqual(Path(scan["cwd"]).resolve(), (self.home / "control.git").resolve())
        report = Path(argv[argv.index("--report-path") + 1]).resolve()
        self.assertNotIn((self.home / "control.git").resolve(), [report] + list(report.parents))
        self.assertNotIn(".gitleaks.toml", config)  # the commit's allowlist is never the config
        body = self.notice("secret scan found 1 possible secret")
        self.assertNotIn("SUPERSECRETVALUE", body)
        item = [l for l in body.splitlines() if l.startswith("- rule")]
        self.assertEqual(len(item), 1, body)  # the newline in the path did not start a second line
        self.assertEqual(item[0].count("`"), 4)  # the backtick in the path did not close the inline code
        spans = item[0].split("`")[1::2]
        self.assertEqual(spans, ["generic-api-key", ("src/abc" + "x" * 300)[:200]])
        self.assertIn("not pushing the branch of #12", out)

    def test_blocked_gitleaks_error(self):
        out = self.run_blocked(gl="error")
        self.assert_nothing_pushed()
        self.assert_blocked_and_not_blocked_again()
        self.notice("secret scan could not run")
        self.assertIn("gitleaks failed on the branch of #12", out)

    def test_blocked_gitleaks_error_without_a_report(self):
        self.run_blocked(gl="noreport")  # exit 2 but no report to read
        self.assert_nothing_pushed()
        self.assert_blocked_and_not_blocked_again()
        self.notice("secret scan could not run")

    def test_blocked_push_failure(self):
        hook = self.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nwhile read old new ref; do case \"$ref\" in refs/heads/feature/*) echo refused >&2; exit 1;; esac; done\n")
        hook.chmod(hook.stat().st_mode | stat.S_IEXEC)
        out = self.run_blocked()
        self.assert_nothing_pushed()
        self.assert_blocked_and_not_blocked_again()
        self.notice("the push failed")
        self.assertIn("push of the blocked branch of #12 failed", out)

    def test_rerun_origin_branch(self):
        self.run_blocked()
        pushed = self.git("rev-parse", "refs/heads/" + self.BRANCH, cwd=self.origin).stdout.strip()
        st = self.current()
        iss = st["issues"]["12"]
        iss["labels"] = [lab for lab in iss["labels"] if not lab["name"].startswith("state:")] + [{"name": "state:ready-to-implement"}]
        self.state_file.write_text(json.dumps(st))
        self.run_blocked(mode="noresult")  # keeps the run directory, so seen.json shows the clone
        seen = self.seen()
        self.assertEqual((seen["branch"], seen["head"]), (self.BRANCH, pushed))


class QueueTests(Base):
    def gh(self):
        os.environ.update({k: v for k, v in self.env().items() if k.startswith("FAKE_GH")})
        os.environ["PATH"] = self.env()["PATH"]
        import gh_issue
        return gh_issue.Gh("octo/demo")

    def cfg(self):
        from spec_lint import read_config
        p = self.tmp / "cfg.yml"
        p.write_text(CONFIG)
        return read_config(str(p))

    def run_queue(self, mode, log=None):
        args = [sys.executable, str(QUEUE), mode, "--root", str(self.tmp), "--config", str(self.tmp / "cfg.yml"), "--repo", "octo/demo"]
        if log:
            args += ["--log", str(log)]
        (self.tmp / "cfg.yml").write_text(CONFIG)
        r = subprocess.run(args, env=self.env(), capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout

    def test_pick_order_priority_then_state_then_age(self):
        self.state([
            issue(1, title="old low refining", labels=("feature", "priority:low", "state:refining"), created="2026-11-01T00:00:00Z"),
            issue(2, title="high ready", labels=("feature", "priority:high", "state:ready-to-implement"), created="2026-12-01T00:00:00Z"),
            issue(3, title="high untriaged", labels=("bug", "priority:high"), created="2026-10-01T00:00:00Z"),
            issue(4, title="epic", labels=("epic", "priority:critical")),
            issue(5, title="no priority", labels=("feature",)),
            issue(6, title="blocked by 2", labels=("feature", "priority:critical", "state:ready-to-implement"), blocked_by=[2]),
            issue(7, title="held", labels=("feature", "priority:critical", "state:refining", "in-progress"),
                  events=[{"event": "labeled", "label": {"name": "in-progress"}, "created_at": queue_mod.now().strftime("%Y-%m-%dT%H:%M:%SZ")}])])
        rc, out = self.run_queue("status")
        self.assertEqual(rc, 0, out)
        self.assertIn("next: implement 2", out.splitlines()[-1])
        self.assertIn("untriaged:", out)
        self.assertIn("(in-progress)", out)
        self.assertIn("blocked by #2", out)
        # status changes nothing
        self.assertEqual([lab["name"] for lab in self.current()["issues"]["7"]["labels"]], ["feature", "priority:critical", "state:refining", "in-progress"])

    def test_needs_human_is_picked_only_with_an_answer(self):
        q = "Questions for a person:\n1. Which? Default: a\n" + MARKER
        self.state([issue(12, labels=("feature", "priority:high", "state:needs-human"),
                          comments=[{"id": 1, "user": {"login": "kris"}, "body": q, "created_at": "2026-12-02T10:00:00Z"}]),
                    issue(13, labels=("feature", "priority:low", "state:refining"))])
        rc, out = self.run_queue("status")
        self.assertIn("next: refine 13", out)
        st = self.current()
        st["issues"]["12"]["comments"].append({"id": 2, "user": {"login": "wendy"}, "body": "1. b", "created_at": "2026-12-02T11:00:00Z"})
        self.state_file.write_text(json.dumps(st))
        rc, out = self.run_queue("status")
        self.assertIn("next: refine 12", out)

    def test_a_reply_that_is_not_an_answer_gets_one_visible_reason(self):
        """#134: status only reports it, next posts the note once, and a second pass posts nothing more."""
        q = "Questions for a person:\n1. Which? Default: a\n" + MARKER
        self.state([issue(12, labels=("feature", "priority:high", "state:needs-human"), comments=[
            {"id": 1, "user": {"login": "kris"}, "body": q, "created_at": "2026-12-02T10:00:00Z"},
            {"id": 2, "user": {"login": "kris"}, "body": "hmm, which is faster?", "created_at": "2026-12-02T11:00:00Z"}])])
        rc, out = self.run_queue("status")
        self.assertIn("unrecognised reply: #12", out)
        self.assertEqual(len(self.current()["issues"]["12"]["comments"]), 2)  # status is read-only
        rc, out = self.run_queue("next")
        comments = self.current()["issues"]["12"]["comments"]
        self.assertEqual(len(comments), 3)
        self.assertIn("did not read your latest comment as an answer", comments[-1]["body"])
        self.assertIn("go with the defaults", comments[-1]["body"])
        self.assertTrue(comments[-1]["body"].rstrip().endswith(MARKER))
        rc, out = self.run_queue("next")
        self.assertEqual(len(self.current()["issues"]["12"]["comments"]), 3)

    def test_stale_claim_is_released_and_blocked_by_next_but_only_marked_by_status(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:refining", "in-progress"),
                          events=[{"event": "labeled", "label": {"name": "in-progress"}, "created_at": "2026-01-01T00:00:00Z"}])])
        rc, out = self.run_queue("status")
        self.assertIn("stale: #12", out)
        self.assertIn("in-progress", [lab["name"] for lab in self.current()["issues"]["12"]["labels"]])
        rc, out = self.run_queue("next")
        self.assertIn("stale: #12", out)
        names = [lab["name"] for lab in self.current()["issues"]["12"]["labels"]]
        self.assertNotIn("in-progress", names)
        self.assertIn("state:blocked", names)
        self.assertIn("older than 24", self.current()["issues"]["12"]["comments"][-1]["body"])
        self.assertIn("next: deps", out)  # nothing else is waiting, and deps has never run

    def test_claim_with_no_labeled_event_is_stale(self):
        self.state([issue(12, labels=("feature", "priority:high", "in-progress"))])
        rc, out = self.run_queue("next")
        self.assertIn("stale: #12", out)
        self.assertIn("state:blocked", [lab["name"] for lab in self.current()["issues"]["12"]["labels"]])

    def test_closed_or_missing_pr_blocks_the_issue(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:pr-open")),
                    issue(13, labels=("feature", "priority:high", "state:pr-open")),
                    issue(14, labels=("feature", "priority:high", "state:pr-open"))],
                   pulls=[{"number": 1, "body": "Fixes #12", "state": "closed", "merged_at": None},
                          {"number": 2, "body": "Fixes #14", "state": "open", "merged_at": None}])
        rc, out = self.run_queue("next")
        st = self.current()
        self.assertIn("state:blocked", [lab["name"] for lab in st["issues"]["12"]["labels"]])
        self.assertIn("closed without a merge", st["issues"]["12"]["comments"][-1]["body"])
        self.assertIn("state:blocked", [lab["name"] for lab in st["issues"]["13"]["labels"]])
        self.assertIn("not found", st["issues"]["13"]["comments"][-1]["body"])
        self.assertIn("state:pr-open", [lab["name"] for lab in st["issues"]["14"]["labels"]])

    def test_feature_budget_blocks_and_a_person_s_reset_clears_it(self):
        log = self.tmp / "runs.log"
        lines = [{"kind": "run", "at": "2026-12-01T00:00:00Z", "issue": 12, "skill": "implement", "cost": 6.0, "result": "Result: state:blocked", "ok": True},
                 {"kind": "run", "at": "2026-12-01T01:00:00Z", "issue": 12, "skill": "implement", "cost": None, "result": "Result: state:blocked", "ok": False}]
        log.write_text("\n".join(json.dumps(l) for l in lines) + "\n")
        # a person set the state back to ready: the last run was blocked, so a reset line is written and the sum restarts
        self.state([issue(12, labels=("feature", "priority:high", "state:ready-to-implement"))])
        rc, out = self.run_queue("next", log=log)
        self.assertIn("reset: #12", out)
        self.assertIn("next: implement 12", out)
        entries = [json.loads(l) for l in log.read_text().splitlines()]
        self.assertEqual(entries[-1]["kind"], "reset")
        # without the reset the unknown cost counts as the session cap and the budget is spent
        log.write_text("\n".join(json.dumps(l) for l in lines) + "\n" + json.dumps(
            {"kind": "run", "at": "2026-12-01T02:00:00Z", "issue": 12, "skill": "implement", "cost": 1.0, "result": "Result: state:pr-open", "ok": True}) + "\n")
        rc, out = self.run_queue("next", log=log)
        self.assertIn("budget: #12 spent 11.00 USD of 10.00", out)
        self.assertIn("state:blocked", [lab["name"] for lab in self.current()["issues"]["12"]["labels"]])

    def test_deps_interval_and_idle(self):
        self.state([])
        rc, out = self.run_queue("next")
        self.assertEqual(out.strip().splitlines()[-1], "next: deps")
        log = self.tmp / "runs.log"
        log.write_text(json.dumps({"kind": "run", "at": queue_mod.now().strftime("%Y-%m-%dT%H:%M:%SZ"), "issue": None,
                                   "skill": "deps", "cost": 0.1, "result": "Result: none", "ok": True}) + "\n")
        rc, out = self.run_queue("next", log=log)
        self.assertEqual(out.strip().splitlines()[-1], "next: idle")

    # ----- #111: the labels of a merged pull request -----

    OLD_CLAIM = [{"event": "labeled", "label": {"name": "in-progress"}, "created_at": "2026-01-01T00:00:00Z"}]

    def names(self, number):
        return [lab["name"] for lab in self.current()["issues"][str(number)]["labels"]]

    def writes(self):
        return [l for l in self.log_file.read_text().splitlines() if "DELETE" in l or "POST" in l or "PATCH" in l] if self.log_file.exists() else []

    def test_merged_label_cleanup_removes_pr_open(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:pr-open"), state="closed")],
                   pulls=[{"number": 1, "body": "Fixes #12", "state": "closed", "merged_at": "2026-12-02T10:00:00Z"}])
        rc, out = self.run_queue("next")
        self.assertEqual(rc, 0, out)
        self.assertIn("pr merged: #12", out)
        self.assertEqual(self.names(12), ["feature", "priority:high"])
        self.assertEqual(self.current()["issues"]["12"]["comments"], [])

    def test_merged_label_cleanup_with_a_stale_claim_is_not_blocked(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:pr-open", "in-progress"), state="closed", events=self.OLD_CLAIM)],
                   pulls=[{"number": 1, "body": "Fixes #12", "state": "closed", "merged_at": "2026-12-02T10:00:00Z"}])
        rc, out = self.run_queue("next")
        self.assertNotIn("stale", out)
        self.assertEqual(self.names(12), ["feature", "priority:high"])
        self.assertEqual(self.current()["issues"]["12"]["comments"], [])

    def test_merged_label_cleanup_leaves_other_pull_requests_alone(self):
        """A closed issue whose PR is closed unmerged, open or missing keeps its labels, even with an old claim; an open one is still blocked."""
        pr = ("feature", "priority:high", "state:pr-open")
        self.state([issue(20, labels=pr, state="closed"),
                    issue(21, labels=pr, state="closed"),
                    issue(22, labels=pr, state="closed"),
                    issue(23, labels=pr + ("in-progress",), state="closed", events=self.OLD_CLAIM),
                    issue(24, labels=pr),
                    issue(25, labels=pr)],
                   pulls=[{"number": 1, "body": "Fixes #20", "state": "closed", "merged_at": None},
                          {"number": 2, "body": "Fixes #21", "state": "open", "merged_at": None},
                          {"number": 3, "body": "Fixes #23", "state": "closed", "merged_at": None},
                          {"number": 4, "body": "Fixes #24", "state": "closed", "merged_at": None},
                          {"number": 5, "body": "Fixes #25", "state": "open", "merged_at": None}])
        rc, out = self.run_queue("next")
        st = self.current()
        for n in (20, 21, 22):
            self.assertEqual(self.names(n), list(pr))
            self.assertEqual(st["issues"][str(n)]["comments"], [])
        self.assertEqual(self.names(23), list(pr) + ["in-progress"])
        self.assertEqual(st["issues"]["23"]["comments"], [])
        self.assertNotIn("stale: #23", out)
        self.assertIn("state:blocked", self.names(24))
        self.assertIn("closed without a merge", st["issues"]["24"]["comments"][-1]["body"])
        self.assertIn("state:pr-open", self.names(25))

    def test_merged_label_cleanup_keeps_the_labels_of_an_open_issue(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:pr-open")),
                    issue(13, labels=("feature", "priority:high", "state:pr-open", "in-progress"),
                          events=[{"event": "labeled", "label": {"name": "in-progress"}, "created_at": queue_mod.now().strftime("%Y-%m-%dT%H:%M:%SZ")}])],
                   pulls=[{"number": 1, "body": "Fixes #12", "state": "closed", "merged_at": "2026-12-02T10:00:00Z"},
                          {"number": 2, "body": "Fixes #13", "state": "closed", "merged_at": "2026-12-02T10:00:00Z"}])
        rc, out = self.run_queue("next")
        for n in (12, 13):
            self.assertIn("state:pr-open", self.names(n))
            self.assertNotIn("state:blocked", self.names(n))
        self.assertIn("in-progress", self.names(13))

    def test_merged_label_cleanup_never_claims_the_closed_issue(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:pr-open"), state="closed")],
                   pulls=[{"number": 1, "body": "Fixes #12", "state": "closed", "merged_at": "2026-12-02T10:00:00Z"}])
        rc, out = self.run_queue("next")
        self.assertNotIn("next: refine 12", out)
        self.assertNotIn("next: implement 12", out)
        self.assertEqual(out.strip().splitlines()[-1], "next: deps")

    def test_merged_label_cleanup_second_pass_writes_nothing_and_dry_pass_writes_nothing(self):
        self.state([issue(12, labels=("feature", "priority:high", "state:pr-open", "in-progress"), state="closed")],
                   pulls=[{"number": 1, "body": "Fixes #12", "state": "closed", "merged_at": "2026-12-02T10:00:00Z"}])
        rc, out = self.run_queue("status")
        self.assertIn("pr merged: #12", out)
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.names(12), ["feature", "priority:high", "state:pr-open", "in-progress"])
        self.run_queue("next")
        self.assertEqual(self.names(12), ["feature", "priority:high"])
        self.log_file.write_text("")
        rc, out = self.run_queue("next")
        self.assertNotIn("pr merged", out)
        self.assertEqual(self.writes(), [])

    def test_search_closed_lists_closed_pr_open_issues_only(self):
        import gh_issue
        self.state([issue(12, labels=("feature", "state:pr-open"), state="closed"),
                    issue(13, labels=("feature", "state:ready-to-implement"), state="closed"),
                    issue(14, labels=("feature", "state:pr-open"))])
        gh = self.gh()
        self.assertEqual([i["number"] for i in gh_issue.search_closed(gh)], [12])
        self.assertEqual([i["number"] for i in gh_issue.search(gh, [], False, None, False)], [14])
        self.log_file.write_text("")
        gh_issue.search_closed(gh)
        self.assertIn("labels=state:pr-open", self.log_file.read_text())
        self.assertIn("state=closed", self.log_file.read_text())

    def test_search_closed_in_the_runner_queue_pass(self):
        if not shutil.which("gitleaks"):  # the runner only checks that it exists; this pass posts no comment
            shim = self.bin / "gitleaks"
            shim.write_text("#!/bin/sh\nexit 0\n")
            shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
        self.state([issue(12, labels=("feature", "priority:high", "state:pr-open", "in-progress"), state="closed")],
                   pulls=[{"number": 1, "body": "Fixes #12", "state": "closed", "merged_at": "2026-12-02T10:00:00Z"}])
        rc, out, _ = self.run_runner("--max-loops", "1")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.names(12), ["feature", "priority:high"])

    def test_states_agree_with_the_helper(self):
        import gh_issue
        self.assertEqual(set(queue_mod.SKILL_FOR) - {None}, set(gh_issue.STATES) - {"state:pr-open", "state:blocked"})


class AdrNumbering(unittest.TestCase):
    """#133: two issues refined before either is implemented must not both take the next ADR number."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        work = self.tmp / "work"
        work.mkdir()

        def g(*a, cwd=work):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"] + list(a),
                           cwd=str(cwd), check=True, capture_output=True)
        g("init", "-q", "-b", "main")
        (work / "spec" / "adr").mkdir(parents=True)
        for n in ("0001-a.md", "0002-b.md"):
            (work / "spec" / "adr" / n).write_text("x\n")
        g("add", "-A")
        g("commit", "-qm", "base")
        g("checkout", "-qb", "feature/9-open-pr")
        (work / "spec" / "adr" / "0003-on-a-branch.md").write_text("x\n")
        g("add", "-A")
        g("commit", "-qm", "branch")
        g("checkout", "-q", "main")
        g("clone", "--bare", "-q", str(work), str(self.tmp / "control.git"))
        self.home = self.tmp / "home"
        (self.home / "pending").mkdir(parents=True)
        r = runner_mod.Runner.__new__(runner_mod.Runner)
        r.home, r.control, r.cfg = str(self.home), str(self.tmp / "control.git"), {"default_branch": "main"}
        r.git = lambda *a, cwd=None, check=True: subprocess.run(["git"] + list(a), cwd=cwd, capture_output=True, text=True)
        self.r = r

    def outbox(self, files, body="", comment=""):
        box = self.tmp / ("outbox%d" % len(list(self.tmp.glob("outbox*"))))
        (box / "adr").mkdir(parents=True)
        for name, text in files.items():
            (box / "adr" / name).write_text(text)
        (box / "body.md").write_text(body)
        (box / "comment.md").write_text(comment)
        return box

    def pend(self, number, *names):
        folder = self.home / "pending" / str(number) / "adr"
        folder.mkdir(parents=True)
        for n in names:
            (folder / n).write_text("x\n")

    def test_a_number_held_on_a_feature_branch_or_pending_for_another_issue_is_not_reused(self):
        self.pend(9, "0004-image.md")
        box = self.outbox({"0003-limit.md": "# Limit\n- Issue: #4\n"}, body="See ADR 0003 and 0003-limit.\n", comment="ADR 0003 written\n")
        lines = self.r.renumber_adrs(4, str(box))
        self.assertEqual(lines, ["renumbered ADR 0003 to 0005"])
        self.assertEqual(sorted(p.name for p in (box / "adr").iterdir()), ["0005-limit.md"])
        self.assertEqual((box / "body.md").read_text(), "See ADR 0005 and 0005-limit.\n")
        self.assertEqual((box / "comment.md").read_text(), "ADR 0005 written\n")

    def test_a_free_number_is_kept_and_nothing_is_rewritten(self):
        box = self.outbox({"0004-limit.md": "x\n"}, body="ADR 0004\n")
        self.assertEqual(self.r.renumber_adrs(4, str(box)), [])
        self.assertEqual([p.name for p in (box / "adr").iterdir()], ["0004-limit.md"])
        self.assertEqual((box / "body.md").read_text(), "ADR 0004\n")

    def test_two_adrs_from_one_run_stay_distinct_and_keep_their_order(self):
        box = self.outbox({"0003-first.md": "x\n", "0004-second.md": "see 0003-first\n"}, body="ADR 0003 and ADR 0004\n")
        self.pend(9, "0004-image.md", "0005-other.md")
        self.r.renumber_adrs(4, str(box))
        names = sorted(p.name for p in (box / "adr").iterdir())
        self.assertEqual(names, ["0006-first.md", "0007-second.md"])
        self.assertEqual((box / "adr" / "0007-second.md").read_text(), "see 0006-first\n")
        self.assertEqual((box / "body.md").read_text(), "ADR 0006 and ADR 0007\n")

    def test_a_later_round_rewriting_the_same_decision_keeps_its_number(self):
        self.pend(4, "0004-limit.md", "0005-store.md")
        box = self.outbox({"0003-limit.md": "revised\n", "0004-new.md": "x\n"})
        self.r.renumber_adrs(4, str(box))
        # the same slug takes the number it already has; a new decision skips the one pending for this issue
        self.assertEqual(sorted(p.name for p in (box / "adr").iterdir()), ["0004-limit.md", "0006-new.md"])


class HostChecksSection(unittest.TestCase):
    """#166: a pull request that changes the runner or a script tells its reviewer to run the host checks."""

    BRANCH = "feature/9-change"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.g("init", "-q", "-b", "main")
        (self.work / "README.md").write_text("x\n")
        self.g("add", "-A")
        self.g("commit", "-qm", "base")
        self.g("clone", "--bare", "-q", str(self.work), str(self.tmp / "origin.git"), cwd=self.tmp)
        self.g("clone", "--bare", "-q", str(self.tmp / "origin.git"), str(self.tmp / "control.git"), cwd=self.tmp)
        self.g("checkout", "-qb", self.BRANCH)
        self.posts = []
        test = self

        class Gh:
            def path(self, name):
                return "repos/o/r/" + name

            def api(self, path, method="GET", body=None, headers=()):
                test.posts.append((path, method, body))
                return {"number": 5}

        def git(*a, cwd=None, check=True):
            done = subprocess.run(["git", "-c", "core.hooksPath=/dev/null"] + list(a), cwd=cwd, capture_output=True, text=True)
            if check and done.returncode:
                raise RuntimeError(done.stderr)
            return done
        r = runner_mod.Runner.__new__(runner_mod.Runner)
        r.control, r.cfg, r.gh, r.git = str(self.tmp / "control.git"), {"default_branch": "main"}, Gh(), git
        self.r = r

    def g(self, *a, cwd=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                        "-c", "core.hooksPath=/dev/null"] + list(a),
                       cwd=str(cwd or self.work), check=True, capture_output=True)

    def publish(self, *paths):
        for p in paths:
            (self.work / p).parent.mkdir(parents=True, exist_ok=True)
            (self.work / p).write_text("y\n")
        self.g("add", "-A")
        self.g("commit", "-qm", "change")
        box = self.tmp / "outbox"
        box.mkdir()
        (box / "branch").write_text(self.BRANCH)
        (box / "pr.md").write_text("Title (#9)\nFixes #9\n\nSummary.\n")
        with mock.patch.object(gh_issue, "set_state"):
            self.r.publish(9, str(box), str(self.work))

    def body(self):
        pulls = [p for p in self.posts if p[0].endswith("pulls") and p[1] == "POST"]
        self.assertEqual(len(pulls), 1)
        return pulls[0][2]["body"]

    def test_host_checks_added_for_a_runner_change(self):
        self.publish("plugins/spike-loop/runner/runner.py")
        body = self.body()
        self.assertEqual(body.count("## Host checks before merge"), 1)
        self.assertIn("`./verify.sh`", body)
        self.assertIn("`tools/test-py39.sh`", body)
        self.assertTrue(body.startswith("Fixes #9"))

    def test_host_checks_added_for_a_script_change(self):
        self.publish("plugins/spike-loop/scripts/x.py", "docs/a.md")
        self.assertEqual(self.body().count("## Host checks before merge"), 1)

    def test_host_checks_not_added_for_docs_only(self):
        self.publish("docs/a.md")
        self.assertNotIn("Host checks before merge", self.body())

    def test_host_checks_not_added_for_tests_only(self):
        self.publish("tests/test_x.py")
        self.assertNotIn("Host checks before merge", self.body())

    def test_host_checks_failing_diff_raises_and_posts_nothing(self):
        self.r.cfg = {"default_branch": "missing"}
        with self.assertRaises(RuntimeError):
            self.publish("plugins/spike-loop/runner/runner.py")
        self.assertEqual(self.posts, [])
        pushed = subprocess.run(["git", "branch", "--list", self.BRANCH], cwd=str(self.tmp / "origin.git"),
                                capture_output=True, text=True).stdout
        self.assertEqual(pushed.strip(), "")


class RunnerUnitTests(unittest.TestCase):
    def test_branch_names(self):
        self.assertEqual(runner_mod.branch_for(12, "Add a Health endpoint!"), "feature/12-add-a-health-endpoint")
        self.assertEqual(runner_mod.branch_for(3, "x" * 100), "feature/3-" + "x" * 40)
        self.assertEqual(runner_mod.branch_for(4, "---"), "feature/4-feature")

    def test_result_parsing(self):
        cost, sub = runner_mod.Runner.parse_result(json.dumps({"type": "result", "total_cost_usd": 0.5, "subtype": "success"}))
        self.assertEqual((cost, sub), (0.5, "success"))
        stream = "\n".join([json.dumps({"type": "system"}), json.dumps({"type": "result", "total_cost_usd": 1, "subtype": "error_max_turns"})])
        self.assertEqual(runner_mod.Runner.parse_result(stream), (1.0, "error_max_turns"))
        self.assertEqual(runner_mod.Runner.parse_result("garbage"), (None, ""))

    def test_kit_hosts_and_matching(self):
        hosts = runner_mod.kit_hosts(runner_mod.KIT)
        self.assertIn("api.anthropic.com", hosts)
        self.assertFalse(any("github" in h for h in hosts))
        self.assertTrue(runner_mod.host_allowed("api.anthropic.com:443", hosts))
        self.assertFalse(runner_mod.host_allowed("api.github.com:443", hosts))
        # the agent kit's own hosts (P6, 2026-12-06) pass the audit; a GitHub host never does
        r = runner_mod.Runner.__new__(runner_mod.Runner)
        reached ={"api.anthropic.com:443": 3, "mcp-proxy.anthropic.com:443": 1, "mcp-gateway.docker.internal:80": 2,
                   "platform.claude.com:443": 4, "api.github.com:443": 1, "pypi.org:443": 1}
        self.assertEqual(r.outside_allowlist({}, reached), ["api.github.com:443"])
        self.assertEqual(r.outside_allowlist({"api.github.com:443": 1}, reached), [])  # only new requests count
        # platform.claude.com is named exactly (#132): a sibling or a look-alike host is still outside
        other = {"platform.claude.com:443": 1, "claude.com:443": 1, "evil.claude.com:443": 1,
                 "platform.claude.com.evil.example:443": 1}
        self.assertEqual(r.outside_allowlist({}, other),
                         ["claude.com:443", "evil.claude.com:443", "platform.claude.com.evil.example:443"])

    def test_allowed_tools_add_the_first_word_of_each_command(self):
        a = type("A", (), {"repo": "o/r", "home": None, "remote": None, "claude": None, "sbx": None, "plugin_dir": None,
                           "default_branch": "main"})()
        r = runner_mod.Runner.__new__(runner_mod.Runner)
        r.cfg = {"allowed_commands": ["./verify.sh", "uv run", "npm test"]}
        tools = r.allowed_tools()
        self.assertIn("Bash(./verify.sh *)", tools)
        self.assertIn("Bash(uv *)", tools)
        self.assertIn("Bash(npm *)", tools)
        self.assertNotIn("Bash(rm *)", tools)
        self.assertTrue(a)


if __name__ == "__main__":
    unittest.main()
