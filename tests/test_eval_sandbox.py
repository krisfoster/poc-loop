"""Tests for the optional --sandbox sbx mode of the eval runner (issue #62). A fake sbx runs everything on this
machine, so no sandbox, model or network is needed. Run: python3 -m unittest discover -s tests
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EVALS = ROOT / "evals"
FAKE = HERE / "fake_claude.py"
FAKE_SBX = HERE / "fake_sbx.py"
sys.path.insert(0, str(EVALS))
sys.path.insert(0, str(HERE))

from harness import runner  # noqa: E402
from harness import sandbox as sandbox_mod  # noqa: E402
import run_eval  # noqa: E402
from test_eval_harness import GOOD, case_from  # noqa: E402


class SbxRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.plugin = runner.build_plugin_copy(ROOT, cls.tmp / "plugin")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(str(cls.tmp), ignore_errors=True)

    def setUp(self):
        self.runs = Path(tempfile.mkdtemp())  # stands in for .cache/sbx-runs: no CLAUDE.md above it
        self.addCleanup(shutil.rmtree, str(self.runs), True)
        self.log = self.runs.parent / ("fake-sbx-%s.log" % self.runs.name)
        self.addCleanup(lambda: self.log.exists() and self.log.unlink())
        net = Path(str(self.log) + ".net.json")
        self.addCleanup(lambda: net.exists() and net.unlink())
        patcher = mock.patch.object(sandbox_mod, "RUNS_DIR", self.runs / "sbx-runs")
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_case(self, case, fail=None, env_extra=None, **cfg):
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        env = {"FAKE_SBX_LOG": str(self.log)}
        env.update(env_extra or {})
        if fail:
            env["FAKE_SBX_FAIL"] = fail
        sb = runner.SandboxConfig((sys.executable, str(FAKE_SBX)), **cfg)
        with mock.patch.dict(os.environ, env):
            r = runner.run_once(case, 1, ROOT, self.plugin, sandbox_mod.PLACEHOLDER_TOKEN, out, EVALS / "fixtures",
                                claude_cmd=(sys.executable, str(FAKE)), keep=True, sandbox=sb)
        return r

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    def seen(self, r):
        return json.loads((Path(r["workspace_kept"]) / "ws" / "seen.json").read_text())

    def test_a_run_uses_one_sandbox_with_only_its_directory_mounted_and_removes_it(self):
        r = self.run_case(case_from("MODE:ok"))
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertTrue(r["passed"])
        run_dir = Path(r["workspace_kept"])
        self.assertEqual(run_dir.parent, self.runs / "sbx-runs")
        creates = [c for c in self.calls() if c[0] == "create"]
        self.assertEqual(len(creates), 1)
        c = creates[0]
        name = c[c.index("--name") + 1]
        self.assertEqual(c[c.index("--skills") + 1], "off")  # the user's shared skills must not load
        self.assertEqual(c[c.index("--static-mcp") + 1], "none")
        self.assertNotIn("--nested", c)
        self.assertEqual(c[-2:], ["claude", str(run_dir)])  # one mount: the run's directory
        tools_kit = str(sandbox_mod.KITS_DIR / "eval-tools")
        self.assertEqual([c[i + 1] for i, a in enumerate(c) if a == "--kit"], [tools_kit])  # the repo's tools kit
        self.assertEqual(r["sandbox"], {"kind": "sbx", "name": name, "agent": "claude", "nested": False,
                                        "kits": [tools_kit], "network_allow": ["api.anthropic.com"],
                                        "trusts_outer_proxy_ca": False})
        self.assertIn(["rm", "--force", name], self.calls())
        self.assertTrue(all(c[3] == name for c in self.calls() if c[0] == "exec"))

    def test_the_session_gets_a_clean_environment_plus_the_proxy_variables(self):
        r = self.run_case(case_from("MODE:ok"))
        seen = self.seen(r)
        self.assertIn("HTTPS_PROXY", seen["env_names"])
        self.assertIn("NO_PROXY", seen["env_names"])
        for dropped in ("GH_TOKEN", "CLAUDE_MODEL"):
            self.assertNotIn(dropped, seen["env_names"])
        self.assertEqual(seen["home"], str(Path(r["workspace_kept"]) / "home"))
        self.assertIn("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", seen["env_names"])  # no telemetry hosts
        self.assertTrue(seen["has_oauth_token"])  # the placeholder: sbx's proxy supplies the real credential
        session = [c for c in self.calls() if c[0] == "exec" and "-p" in c]
        self.assertEqual(len(session), 1)
        self.assertIn("PATH=%s" % sandbox_mod.SBX_PATH, session[0])
        self.assertEqual(session[0][2], str(Path(r["workspace_kept"]) / "ws"))  # -w: the session's directory

    def test_nested_and_kits_are_passed_to_create(self):
        r = self.run_case(case_from("MODE:ok"), nested=True, kits=("./tools-kit", "org/kit:1"))
        self.assertEqual(r["status"], "ok", r.get("reason"))
        c = [c for c in self.calls() if c[0] == "create"][0]
        self.assertIn("--nested", c)
        self.assertEqual([c[i + 1] for i, a in enumerate(c) if a == "--kit"],
                         [str(sandbox_mod.KITS_DIR / "eval-tools"), "./tools-kit", "org/kit:1"])
        self.assertTrue(r["sandbox"]["nested"])

    def test_a_failed_create_is_a_harness_failure_and_cleanup_is_still_tried(self):
        r = self.run_case(case_from("MODE:ok"), fail="create")
        self.assertEqual(r["status"], "harness_failure")
        self.assertIn("sbx create exited 1", r["reason"])
        self.assertTrue(any(c[0] == "rm" for c in self.calls()))
        self.assertFalse(any(c[0] == "exec" and "-p" in c for c in self.calls()))

    def test_an_instruction_file_above_the_run_directory_is_refused(self):
        (self.runs / "CLAUDE.md").write_text("planted\n")
        r = self.run_case(case_from("MODE:ok"))
        self.assertEqual(r["status"], "harness_failure")
        self.assertIn("in the sandbox", r["reason"])
        self.assertIn(str(self.runs / "CLAUDE.md"), r["reason"])

    def test_the_sandbox_images_own_guidance_file_is_moved_aside_and_nothing_else(self):
        guidance = self.runs / ".claude" / "CLAUDE.md"  # stands in for /home/agent/.claude/CLAUDE.md
        guidance.parent.mkdir()
        with mock.patch.object(sandbox_mod, "SBX_GUIDANCE", str(guidance)):
            guidance.write_text("<!-- sbx:guidance start -->\nsbx text\n")
            r = self.run_case(case_from("MODE:ok"))
            self.assertEqual(r["status"], "ok", r.get("reason"))
            self.assertEqual(r["sandbox_moved_aside"], [str(guidance)])
            self.assertFalse(guidance.exists())
            # A file at that path that is not sbx's guidance is the user's: refused, not moved.
            guidance.write_text("planted\n")
            r = self.run_case(case_from("MODE:ok"))
            self.assertEqual(r["status"], "harness_failure")
            self.assertIn(str(guidance), r["reason"])
            self.assertTrue(guidance.exists())

    def test_inside_a_sandbox_the_eval_sandbox_trusts_the_outer_proxy_ca(self):
        ca = self.runs / "outer-ca.crt"
        ca.write_text("-----BEGIN CERTIFICATE-----\nfake\n-----END CERTIFICATE-----\n")
        with mock.patch.object(sandbox_mod, "OUTER_PROXY_CA", str(ca)), \
                mock.patch.object(sandbox_mod, "inside_sandbox", lambda environ=None: True):
            r = self.run_case(case_from("MODE:ok"))
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertTrue(r["sandbox"]["trusts_outer_proxy_ca"])
        calls = [c for c in self.calls() if c[0] == "exec" and "sudo" in c]
        self.assertEqual(len(calls), 1)
        self.assertIn("update-ca-certificates", " ".join(calls[0]))

    def test_setup_and_command_exit_graders_run_in_the_sandbox(self):
        case = case_from("MODE:ok", setup=[["sh", "-c", "echo set > from-setup.txt"]],
                         graders=[{"type": "command_exit", "argv": ["sh", "-c", "test -f from-setup.txt && exit 3"],
                                   "code": 3}])
        r = self.run_case(case)
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertTrue(r["passed"], r["grader_results"])
        execs = [c for c in self.calls() if c[0] == "exec"]
        self.assertTrue(any("echo set > from-setup.txt" in c for c in execs))
        self.assertTrue(any("test -f from-setup.txt && exit 3" in c for c in execs))
        grader = [c for c in execs if "test -f from-setup.txt && exit 3" in c][0]
        self.assertFalse(any(a.startswith("CLAUDE_CODE_OAUTH_TOKEN=") for a in grader))  # graders never get it

    def test_hide_tools_builds_its_path_inside_the_sandbox(self):
        r = self.run_case(case_from("MODE:ok", hide_tools=["git"]))
        self.assertEqual(r["status"], "ok", r.get("reason"))
        seen = self.seen(r)
        self.assertFalse(seen["git_found"])
        self.assertTrue(seen["python3_found"])
        self.assertTrue(any(c[0] == "exec" and "python3" in c for c in self.calls()))

    def test_git_after_the_session_runs_in_the_sandbox_not_on_the_host(self):
        # The model can set core.fsmonitor or a filter in the repo; host git would run it (found in review).
        case = case_from("MODE:ok", git=True, graders=[{"type": "git_clean_history", "commits": 1}])
        host_git = []
        real_git = runner._git

        def spy(args, cwd, home, date=None):
            host_git.append(args[0])
            return real_git(args, cwd, home, date)
        real_run, direct_git = subprocess.run, []

        def watch(cmd, *a, **kw):  # every git started on this machine, by any module
            if cmd and cmd[0] == "git":
                direct_git.append(cmd)
            return real_run(cmd, *a, **kw)
        with mock.patch.object(runner, "_git", spy), mock.patch.object(subprocess, "run", watch):
            r = self.run_case(case)
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertTrue(r["passed"], r["grader_results"])
        self.assertEqual(set(host_git), {"init", "add", "commit", "rev-parse"})  # fixture setup, before the session
        self.assertEqual(len(direct_git), len(host_git))  # no other git ran on this machine
        execs = [" ".join(c) for c in self.calls() if c[0] == "exec"]
        self.assertTrue(any("worktree list --porcelain" in c for c in execs))
        self.assertTrue(any("rev-list --count HEAD" in c for c in execs))

    def test_a_command_sbx_could_not_run_does_not_pass_a_nonzero_grader(self):
        case = case_from("MODE:ok", graders=[{"type": "command_exit", "argv": ["./verify.sh"], "nonzero": True}])
        with mock.patch.dict(os.environ, {"FAKE_SBX_EXEC_125": "./verify.sh"}):
            r = self.run_case(case)
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertFalse(r["passed"])
        self.assertIn("exit 125", r["grader_results"][0]["explanation"])
        missing = case_from("MODE:ok", graders=[{"type": "command_exit", "argv": ["no-such-tool-xyz"], "nonzero": True}])
        r = self.run_case(missing)
        self.assertFalse(r["passed"])
        self.assertIn("not found in the sandbox", r["grader_results"][0]["explanation"])

    def test_a_timed_out_grader_stops_the_sandbox(self):
        case = case_from("MODE:ok", graders=[{"type": "command_exit", "argv": ["sleep", "5"], "code": 0, "timeout_s": 1}])
        r = self.run_case(case)
        self.assertFalse(r["passed"])
        self.assertIn("timed out", r["grader_results"][0]["explanation"])
        self.assertTrue(any(c[0] == "stop" for c in self.calls()))

    def test_a_failed_rm_is_reported_and_the_run_directory_is_kept(self):
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        sb = runner.SandboxConfig((sys.executable, str(FAKE_SBX)))
        with mock.patch.dict(os.environ, {"FAKE_SBX_LOG": str(self.log), "FAKE_SBX_FAIL": "rm"}):
            r = runner.run_once(case_from("MODE:ok"), 1, ROOT, self.plugin, sandbox_mod.PLACEHOLDER_TOKEN, out,
                                EVALS / "fixtures", claude_cmd=(sys.executable, str(FAKE)), keep=False, sandbox=sb)
        self.assertIn("sbx rm %s exited 1" % r["sandbox"]["name"], r["sandbox_cleanup_error"])
        self.assertTrue(Path(r["workspace_kept"]).is_dir())  # not deleted from under a sandbox that is still there

    def test_file_graders_do_not_follow_a_symlink_out_of_the_workspace(self):
        outside = self.runs / "host-secret.txt"
        outside.write_text("host secret\n")
        case = case_from("MODE:ok", setup=[["ln", "-s", str(outside), "notes.txt"]],
                         graders=[{"type": "file_regex", "path": "notes.txt", "pattern": "secret"}])
        r = self.run_case(case)
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertFalse(r["passed"])
        self.assertIn("resolves outside the workspace", r["grader_results"][0]["explanation"])
        self.assertNotIn("host secret", json.dumps(r))

    def test_hosts_the_session_reached_are_recorded_and_one_outside_the_allowlist_makes_the_run_invalid(self):
        r = self.run_case(case_from("MODE:ok"), env_extra={"FAKE_SBX_REACH": "api.anthropic.com:443",
                                                            "FAKE_SBX_BLOCK": "exfil.example:443"})
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertEqual(r["network"]["reached"], ["api.anthropic.com:443"])
        self.assertEqual(r["network"]["blocked"], ["exfil.example:443"])
        self.assertEqual(r["network"]["outside_allowlist"], [])
        r = self.run_case(case_from("MODE:ok"), env_extra={"FAKE_SBX_REACH": "api.anthropic.com:443,evil.example:443"})
        self.assertEqual(r["status"], "invalid")
        self.assertIn("evil.example:443", r["reason"])
        self.assertFalse(r["passed"])

    def test_traffic_outside_the_session_is_not_counted(self):
        case = case_from("MODE:ok", setup=[["true"]])
        r = self.run_case(case, env_extra={"FAKE_SBX_SETUP_REACH": "pypi.org:443"})
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertEqual(r["network"]["reached"], [])

    def test_an_unreadable_policy_log_invalidates_the_run_unless_the_policy_denies_by_default(self):
        r = self.run_case(case_from("MODE:ok"), fail="policy-log")
        self.assertEqual(r["status"], "invalid")
        self.assertIn("could not read sbx policy log", r["reason"])
        self.assertIn("could not be read", r["network"]["error"])
        r = self.run_case(case_from("MODE:ok"), fail="policy-log", enforced=True)
        self.assertEqual(r["status"], "ok", r.get("reason"))

    def test_the_whole_run_is_recorded_setup_included(self):
        case = case_from("MODE:ok", setup=[["true"]])
        r = self.run_case(case, env_extra={"FAKE_SBX_SETUP_REACH": "pypi.org:443", "FAKE_SBX_REACH": "api.anthropic.com:443"})
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertEqual(r["run_network"]["allowed"], ["api.anthropic.com:443", "pypi.org:443"])
        self.assertEqual(r["run_network"]["outside_allowlist"], ["pypi.org:443"])

    def test_a_web_case_gets_the_web_kit_and_a_case_can_ask_for_a_repo_kit(self):
        r = self.run_case(case_from("MODE:ok", allowed_tools=["Read", "WebFetch"], sandbox_kits=["eval-docker"]),
                          env_extra={"FAKE_SBX_REACH": "docs.python.org:443"})
        self.assertEqual(r["status"], "ok", r.get("reason"))
        kits = [Path(k).name for k in r["sandbox"]["kits"]]
        self.assertEqual(kits, ["eval-tools", "eval-web", "eval-docker"])
        self.assertIn("**", r["sandbox"]["network_allow"])
        self.assertIn("registry-1.docker.io", r["sandbox"]["network_allow"])
        self.assertEqual(r["network"]["outside_allowlist"], [])


class SbxCliTests(unittest.TestCase):
    def write_case(self, d, **over):
        (Path(d) / "poc-log").mkdir()
        (Path(d) / "poc-log" / "basic.json").write_text(json.dumps(dict(GOOD, **over)))

    def test_sandbox_mode_runs_broad_grants_without_consent_and_without_the_token(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as out:
            self.write_case(d, allowed_tools=["Bash"], prompt="MODE:ok")
            calls = []

            def fake_run_once(*a, **kw):
                calls.append(kw)
                return {"passed": True, "status": "ok", "cost_usd": 0.01, "case": "poc-log/basic",
                        "stage": "poc-log", "set": "tune"}
            boom = mock.Mock(side_effect=AssertionError("sandbox mode must not need the eval token"))
            err = io.StringIO()
            with mock.patch.object(run_eval, "CASES_DIR", Path(d)), mock.patch.object(runner, "run_once", fake_run_once), \
                    mock.patch.object(runner, "load_token", boom), contextlib.redirect_stderr(err), \
                    contextlib.redirect_stdout(io.StringIO()):
                code = run_eval.main(["run", "--runs", "1", "--out", out, "--sandbox", "sbx",
                                      "--sbx-cmd", "%s %s" % (sys.executable, FAKE_SBX)])
            self.assertEqual(code, 0)
            self.assertIsInstance(calls[0]["sandbox"], runner.SandboxConfig)
            self.assertIn("billed to the Anthropic login stored in sbx", err.getvalue())

    def test_without_sbx_nothing_starts(self):
        with tempfile.TemporaryDirectory() as d:
            self.write_case(d)
            boom = mock.Mock(side_effect=AssertionError("must not start a run"))
            for sbx_cmd, env, want in (("/nonexistent/sbx", {}, "could not be run"),
                                       ("%s %s" % (sys.executable, FAKE_SBX), {"FAKE_SBX_POLICY_UNSET": "1"}, "sbx policy init"),
                                       ("%s %s" % (sys.executable, FAKE_SBX), {"FAKE_SBX_FAIL": "ls"}, "not answering")):
                err = io.StringIO()
                with mock.patch.object(run_eval, "CASES_DIR", Path(d)), mock.patch.object(runner, "run_once", boom), \
                        mock.patch.dict(os.environ, env), contextlib.redirect_stderr(err):
                    self.assertEqual(run_eval.main(["run", "--sandbox", "sbx", "--sbx-cmd", sbx_cmd]), 2)
                self.assertIn(want, err.getvalue())

    def test_sbx_flags_need_sandbox_mode_and_a_local_marketplace_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            self.write_case(d)
            boom = mock.Mock(side_effect=AssertionError("must not start a run"))
            for argv, want in ((["run", "--sbx-nested"], "need --sandbox sbx"),
                               (["run", "--sbx-kit", "x"], "need --sandbox sbx"),
                               (["run", "--sandbox", "sbx", "--installed", d], "not visible inside the sandbox")):
                err = io.StringIO()
                with mock.patch.object(run_eval, "CASES_DIR", Path(d)), mock.patch.object(runner, "run_once", boom), \
                        contextlib.redirect_stderr(err):
                    self.assertEqual(run_eval.main(argv + ["--sbx-cmd", "%s %s" % (sys.executable, FAKE_SBX)]), 2)
                self.assertIn(want, err.getvalue())

    def test_a_policy_that_allows_any_host_is_reported_as_audited(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as out:
            self.write_case(d, prompt="MODE:ok")
            seen = []

            def fake_run_once(*a, **kw):
                seen.append(kw["sandbox"].enforced)
                return {"passed": True, "status": "ok", "cost_usd": 0.01, "case": "poc-log/basic",
                        "stage": "poc-log", "set": "tune"}
            for env, enforced, notice in (({}, False, True), ({"FAKE_SBX_DEFAULT_DENY": "1"}, True, False)):
                err = io.StringIO()
                with mock.patch.object(run_eval, "CASES_DIR", Path(d)), mock.patch.object(runner, "run_once", fake_run_once), \
                        mock.patch.dict(os.environ, env), contextlib.redirect_stderr(err), \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(run_eval.main(["run", "--runs", "1", "--out", out, "--sandbox", "sbx",
                                                    "--sbx-cmd", "%s %s" % (sys.executable, FAKE_SBX)]), 0)
                self.assertEqual(seen[-1], enforced)
                self.assertEqual("audited from `sbx policy log`, not enforced" in err.getvalue(), notice)

    def test_inside_a_sandbox_without_nesting_nothing_starts(self):
        with tempfile.TemporaryDirectory() as d:
            self.write_case(d)
            boom = mock.Mock(side_effect=AssertionError("must not start a run"))
            err = io.StringIO()
            with mock.patch.object(run_eval, "CASES_DIR", Path(d)), mock.patch.object(runner, "run_once", boom), \
                    mock.patch.dict(os.environ, {"IS_SANDBOX": "1", "SANDBOX_NAME": "outer"}), \
                    mock.patch.object(sandbox_mod.os.path, "exists", lambda p: False if p == "/dev/kvm" else os.path.lexists(p)), \
                    contextlib.redirect_stderr(err):
                self.assertEqual(run_eval.main(["run", "--sandbox", "sbx", "--sbx-cmd", "%s %s" % (sys.executable, FAKE_SBX)]), 2)
            self.assertIn("recreate the outer sandbox with --nested", err.getvalue())

    def test_without_the_flag_broad_grants_still_need_consent(self):
        with tempfile.TemporaryDirectory() as d:
            self.write_case(d, allowed_tools=["Bash"])
            err = io.StringIO()
            with mock.patch.object(run_eval, "CASES_DIR", Path(d)), contextlib.redirect_stderr(err):
                self.assertEqual(run_eval.main(["run"]), 2)
            self.assertIn("--sandbox sbx", err.getvalue())
            self.assertIn("--unsandboxed-ok", err.getvalue())


class SandboxUnitTests(unittest.TestCase):
    def test_nesting_needs_macos_apple_silicon_m3_or_later(self):
        self.assertIsNone(sandbox_mod.nesting_problem("Darwin", "arm64", "Apple M3 Pro"))
        self.assertIsNone(sandbox_mod.nesting_problem("Darwin", "arm64", "Apple M5 Max"))
        self.assertIn("M3 or later", sandbox_mod.nesting_problem("Darwin", "arm64", "Apple M2"))
        self.assertIn("Linux x86_64", sandbox_mod.nesting_problem("Linux", "x86_64", ""))

    def test_inside_a_sandbox_nesting_depends_on_kvm(self):
        self.assertIsNone(sandbox_mod.nesting_problem(in_sandbox=True, kvm=True))
        self.assertIn("--nested", sandbox_mod.nesting_problem(in_sandbox=True, kvm=False))
        self.assertTrue(sandbox_mod.inside_sandbox({"IS_SANDBOX": "1", "SANDBOX_NAME": "outer"}))
        self.assertFalse(sandbox_mod.inside_sandbox({"IS_SANDBOX": "1"}))  # set by hand outside sbx, too
        self.assertFalse(sandbox_mod.inside_sandbox({"SANDBOX_NAME": "outer"}))
        self.assertFalse(sandbox_mod.inside_sandbox({}))

    def test_run_directories_stay_under_the_home_directory(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as elsewhere:
            repo = Path(home) / "repos" / "x"
            self.assertEqual(sandbox_mod.runs_dir(home, repo), repo.resolve() / ".cache" / "sbx-runs")
            self.assertEqual(sandbox_mod.runs_dir(home, elsewhere),
                             Path(home).resolve() / ".cache" / "spike-loop" / "sbx-runs")

    def test_host_patterns_follow_sbx(self):
        allowed = sandbox_mod.host_allowed
        self.assertTrue(allowed("api.anthropic.com:443", ["api.anthropic.com"]))
        self.assertFalse(allowed("api.anthropic.com.evil.example:443", ["api.anthropic.com"]))
        self.assertTrue(allowed("a.example.com", ["*.example.com"]))
        self.assertFalse(allowed("a.b.example.com", ["*.example.com"]))
        self.assertTrue(allowed("a.b.example.com", ["**.example.com"]))
        self.assertTrue(allowed("anything:80", ["**"]))
        self.assertTrue(allowed("example.com:443", ["example.com:443"]))
        self.assertFalse(allowed("example.com:8000", ["example.com:443"]))

    def test_a_count_that_went_down_counts_as_reached(self):
        d = sandbox_mod.network_delta({"allowed": {"a:443": 5, "b:443": 2, "c:443": 1}, "blocked": {}},
                                      {"allowed": {"a:443": 5, "b:443": 1}, "blocked": {}})
        self.assertEqual(d["allowed"], ["b:443", "c:443"])

    def test_the_repo_kits_declare_their_runtime_hosts(self):
        self.assertEqual(sandbox_mod.runtime_allow(sandbox_mod.kit_dir("eval-tools")), ["api.anthropic.com"])
        self.assertEqual(sandbox_mod.runtime_allow(sandbox_mod.kit_dir("eval-web")), ["**"])
        self.assertIn("registry-1.docker.io", sandbox_mod.runtime_allow(sandbox_mod.kit_dir("eval-docker")))
        self.assertEqual(sandbox_mod.runtime_allow("org/kit:1"), [])  # not a local directory
        # An install-phase host is not a runtime host.
        self.assertNotIn("deb.debian.org", sandbox_mod.runtime_allow(sandbox_mod.kit_dir("eval-tools")))

    def test_wrap_passes_exactly_the_given_variables_and_keeps_spaces(self):
        argv = sandbox_mod.wrap(["sh", "-c", 'printf "%s|%s|%s" "$A" "${GH_TOKEN-unset}" "$HTTPS_PROXY"'],
                                {"A": "two words", "PATH": "/usr/bin:/bin"})
        out = subprocess.run(argv, env={"GH_TOKEN": "x", "HTTPS_PROXY": "http://p:1", "PATH": "/usr/bin:/bin"},
                             capture_output=True, text=True).stdout
        self.assertEqual(out, "two words|unset|http://p:1")


if __name__ == "__main__":
    unittest.main()
