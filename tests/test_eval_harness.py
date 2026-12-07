"""Tests for evals/harness. No model, no network, standard library only.
Run: python3 -m unittest discover -s tests
"""
import contextlib
import copy
import io
import json
import os
import re
import shutil
import socket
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
sys.path.insert(0, str(EVALS))

from harness import cases as cases_mod  # noqa: E402
from harness import events as ev  # noqa: E402
from harness import graders as graders_mod  # noqa: E402
from harness import report as report_mod  # noqa: E402
from harness import runner  # noqa: E402
import run_eval  # noqa: E402

HAVE_GIT = shutil.which("git") is not None

GOOD = {
    "id": "basic", "stage": "poc-log", "set": "tune", "prompt": "hello", "fixture": "poc-log-basic",
    "allowed_tools": ["Read"], "graders": [{"type": "file_exists", "path": "LOG.md"}],
}


def case_from(prompt="MODE:ok", **over):
    raw = dict(GOOD, prompt=prompt, **over)
    case, errs = cases_mod.validate(raw, str(EVALS / "cases" / "poc-log" / "basic.json"), EVALS / "fixtures")
    assert case, errs
    return case


class TurnsCaseTests(unittest.TestCase):
    def test_turns_are_checked(self):
        for bad in ("one message", [""], ["ok", 3], ["m"] * (cases_mod.MAX_TURNS + 1)):
            raw = dict(GOOD, turns=bad)
            case, errs = cases_mod.validate(raw, str(EVALS / "cases" / "poc-log" / "basic.json"), EVALS / "fixtures")
            self.assertIsNone(case, bad)
            self.assertTrue(any("turns" in e for e in errs), errs)

    def test_each_turn_counts_toward_the_run_cap(self):
        case = case_from("MODE:ok", turns=["a", "b"], max_cost_usd=0.5)
        self.assertAlmostEqual(case.run_cap_usd, 1.5)
        self.assertAlmostEqual(case_from("MODE:ok", max_cost_usd=0.5).run_cap_usd, 0.5)


class CaseTests(unittest.TestCase):
    def check(self, mutate, expect):
        raw = copy.deepcopy(GOOD)
        mutate(raw)
        case, errs = cases_mod.validate(raw, "cases/poc-log/basic.json", EVALS / "fixtures")
        self.assertIsNone(case)
        joined = "\n".join(errs)
        self.assertIn("cases/poc-log/basic.json", joined)  # names the file
        self.assertIn(expect, joined)  # names the field

    def test_good_case_loads(self):
        case, errs = cases_mod.validate(copy.deepcopy(GOOD), "cases/poc-log/basic.json", EVALS / "fixtures")
        self.assertEqual(errs, [])
        self.assertEqual(case.name, "poc-log/basic")

    def test_bad_fields_name_the_field(self):
        self.check(lambda r: r.pop("prompt"), "field 'prompt'")
        self.check(lambda r: r.update(n_runs=0), "field 'n_runs'")
        self.check(lambda r: r.update(n_runs=True), "field 'n_runs'")
        self.check(lambda r: r.update(sandbox_kits=["no-such-kit"]), "field 'sandbox_kits'")
        self.check(lambda r: r.update(sandbox_kits="eval-docker"), "field 'sandbox_kits'")
        self.check(lambda r: r.update(set="other"), "field 'set'")
        self.check(lambda r: r.update(max_cost_usd=0.05), "field 'max_cost_usd'")
        self.check(lambda r: r.update(fixture="nope"), "field 'fixture'")
        self.check(lambda r: r.update(stage="wrong"), "field 'stage'")
        self.check(lambda r: r.update(bogus=1), "field 'bogus'")
        self.check(lambda r: r.update(graders=[{"type": "nope"}]), "graders[0].type")
        self.check(lambda r: r.update(graders=[{"type": "file_regex", "path": "x"}]), "graders[0].pattern")

    def test_cwd_and_add_root_dir_are_validated(self):
        self.check(lambda r: r.update(cwd="/etc"), "field 'cwd'")
        self.check(lambda r: r.update(cwd="../x"), "field 'cwd'")
        self.check(lambda r: r.update(cwd="sub/../.."), "field 'cwd'")
        self.check(lambda r: r.update(cwd=""), "field 'cwd'")
        self.check(lambda r: r.update(cwd="no/such/dir"), "field 'cwd'")  # must exist in the fixture
        self.check(lambda r: r.update(add_root_dir="yes"), "field 'add_root_dir'")
        good = dict(copy.deepcopy(GOOD), fixture="poc-log-specs", cwd="sub/deep", add_root_dir=True)
        case, errs = cases_mod.validate(good, "cases/poc-log/basic.json", EVALS / "fixtures")
        self.assertEqual(errs, [])
        self.assertEqual((case.cwd, case.add_root_dir), ("sub/deep", True))
        default, _ = cases_mod.validate(copy.deepcopy(GOOD), "cases/poc-log/basic.json", EVALS / "fixtures")
        self.assertEqual((default.cwd, default.add_root_dir), (".", False))

    def test_loader_rejects_before_any_run_and_real_cases_load(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "poc-log").mkdir()
            (Path(d) / "poc-log" / "basic.json").write_text('{"id": "basic"}')
            with self.assertRaises(cases_mod.CaseError) as cm:
                cases_mod.load_cases(d, EVALS / "fixtures")
            self.assertIn("basic.json", str(cm.exception))
        self.assertTrue(cases_mod.load_cases(EVALS / "cases", EVALS / "fixtures", set_filter="all"))


class EventTests(unittest.TestCase):
    def test_last_result_index_wins_and_garbage_is_counted(self):
        lines = [
            "not json",
            json.dumps({"type": "system", "subtype": "init", "claude_code_version": "1", "apiKeySource": "none"}),
            json.dumps({"type": "result", "result_index": 0, "result": "stale", "total_cost_usd": 0.5}),
            json.dumps({"type": "result", "result_index": 1, "result": "final", "total_cost_usd": 0.5}),
        ]
        events, bad = ev.parse_lines(lines)
        summary, init = ev.summarise_events(events)
        self.assertEqual(bad, 1)
        self.assertEqual(summary["final_text"], "final")
        self.assertEqual(summary["n_result_events"], 2)

    def test_tool_calls_and_denials(self):
        events = [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Agent", "input": {}}]}},
            {"type": "assistant", "parent_tool_use_id": "t", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {}}]}},
            {"type": "result", "permission_denials": [{"tool_name": "Bash", "tool_input": {"command": "x"}}]},
        ]
        s, _ = ev.summarise_events(events)
        self.assertEqual([(c["name"], c["child"]) for c in s["tool_calls"]], [("Agent", False), ("Read", True)])
        self.assertEqual(len(s["permission_denials"]), 1)

    def test_denied_calls_are_marked_by_tool_use_id(self):
        events = [
            {"type": "assistant", "parent_tool_use_id": "t", "message": {"content": [
                {"type": "tool_use", "id": "u1", "name": "Bash", "input": {"command": "R=/x; git -C $R diff"}},
                {"type": "tool_use", "id": "u2", "name": "Bash", "input": {"command": "git -C /x diff"}}]}},
            {"type": "result", "permission_denials": [{"tool_name": "Bash", "tool_use_id": "u1", "tool_input": {}}]},
        ]
        s, _ = ev.summarise_events(events)
        self.assertEqual([c["denied"] for c in s["tool_calls"]], [True, False])

    def test_an_agent_call_keeps_its_subagent_type_past_a_long_brief(self):
        # #73: with sorted keys a long prompt pushed subagent_type past the 600-character cut.
        events = [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "name": "Agent", "input": {
            "description": "Review", "prompt": "x" * 900, "subagent_type": "spike-loop:design-reviewer"}}]}}]
        s, _ = ev.summarise_events(events)
        shown = s["tool_calls"][0]["input"]
        self.assertTrue(shown.startswith('{"subagent_type": "spike-loop:design-reviewer"'), shown[:80])
        self.assertLessEqual(len(shown), 603)

    def test_child_calls_name_their_agent(self):
        events = [
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "a1", "name": "Agent", "input": {"subagent_type": "spike-loop:reviewer-lite"}},
                {"type": "tool_use", "id": "a2", "name": "Agent", "input": {"subagent_type": "spike-loop:packager"}}]}},
            {"type": "assistant", "parent_tool_use_id": "a1", "message": {"content": [{"type": "tool_use", "id": "u1", "name": "Bash", "input": {}}]}},
            {"type": "assistant", "parent_tool_use_id": "a2", "message": {"content": [{"type": "tool_use", "id": "u2", "name": "Bash", "input": {}}]}},
        ]
        s, _ = ev.summarise_events(events)
        self.assertEqual([c["agent"] for c in s["tool_calls"]], [None, None, "spike-loop:reviewer-lite", "spike-loop:packager"])

    def test_a_refused_tool_result_marks_the_call_denied(self):
        # The final permission_denials list can miss a subagent's denial (seen in coverage-old-poc).
        events = [
            {"type": "assistant", "parent_tool_use_id": "t", "message": {"content": [
                {"type": "tool_use", "id": "u1", "name": "Bash", "input": {"command": "cat a; ./verify.sh"}},
                {"type": "tool_use", "id": "u2", "name": "Bash", "input": {"command": "./verify.sh"}}]}},
            {"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "u1", "is_error": True,
                 "content": "This Bash command contains multiple operations. The following part requires approval: cat a"},
                {"type": "tool_result", "tool_use_id": "u2", "is_error": True, "content": "Exit code 1 check failed"}]}},
            {"type": "result", "permission_denials": []},
        ]
        s, _ = ev.summarise_events(events)
        self.assertEqual([c["denied"] for c in s["tool_calls"]], [True, False])

    def test_isolation_check(self):
        ok = {"mcp_servers": [], "tools": ["Bash"], "plugins": [{"name": "spike-loop"}], "agents": ["claude", "spike-loop:x"], "apiKeySource": "none"}
        self.assertEqual(ev.check_isolation(ok), [])
        self.assertTrue(ev.check_isolation(None))
        self.assertTrue(ev.check_isolation(dict(ok, mcp_servers=[{"name": "c"}])))
        self.assertTrue(ev.check_isolation(dict(ok, tools=["mcp__x__y"])))
        self.assertTrue(ev.check_isolation(dict(ok, plugins=[{"name": "my-own-plugin"}])))
        self.assertTrue(ev.check_isolation(dict(ok, agents=["claude", "researcher-internal"])))
        self.assertTrue(ev.check_isolation(dict(ok, apiKeySource="ANTHROPIC_API_KEY")))
        self.assertEqual(ev.check_isolation(dict(ok, skills=["spike-loop:poc-log", "debug"])), [])
        self.assertTrue(ev.check_isolation(dict(ok, skills=["spike-loop:poc-log", "my-own-user-skill"])))

    def test_isolation_confirms_config_dir_and_cwd_from_init(self):
        with tempfile.TemporaryDirectory() as d:
            cfg, ws = os.path.join(d, "cc"), os.path.join(d, "ws")
            os.makedirs(cfg), os.makedirs(ws)
            ok = {"mcp_servers": [], "tools": [], "plugins": [], "agents": [], "apiKeySource": "none",
                  "memory_paths": {"auto": os.path.join(cfg, "projects", "x", "memory") + "/"}, "cwd": ws}
            self.assertEqual(ev.check_isolation(ok, config_dir=cfg, cwd=ws), [])
            self.assertTrue(ev.check_isolation(dict(ok, memory_paths={"auto": "/Users/someone/.claude/projects/x/"}), config_dir=cfg, cwd=ws))
            self.assertTrue(ev.check_isolation(dict(ok, memory_paths=None), config_dir=cfg, cwd=ws))
            self.assertTrue(ev.check_isolation(dict(ok, cwd="/elsewhere"), config_dir=cfg, cwd=ws))

    def test_redaction(self):
        text = "key sk-ant-abc123_DEF-xyz and my-secret-value here"
        out = ev.redact(text, ("my-secret-value",))
        self.assertNotIn("sk-ant", out)
        self.assertNotIn("my-secret-value", out)


class GraderTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        (Path(self.d) / "LOG.md").write_text("## 2026-11-25 10:00 a\n## 2026-11-25 11:00 b\n")
        self.ctx = {"workspace": self.d, "summary": {"permission_denials": [], "tool_calls": [{"name": "Bash"}]}}

    def tearDown(self):
        shutil.rmtree(self.d)

    def run_one(self, spec):
        return graders_mod.run_graders([spec], self.ctx)[0]["passed"]

    def test_file_graders(self):
        self.assertTrue(self.run_one({"type": "file_exists", "path": "LOG.md"}))
        self.assertFalse(self.run_one({"type": "file_exists", "path": "nope"}))
        self.assertTrue(self.run_one({"type": "file_exists", "path": "nope", "exists": False}))
        rx = {"type": "file_regex", "path": "LOG.md", "pattern": r"^## \d{4}-\d{2}-\d{2} \d{2}:\d{2} ", "flags": "m"}
        self.assertTrue(self.run_one(dict(rx, count=2)))
        self.assertFalse(self.run_one(dict(rx, count=3)))
        self.assertFalse(self.run_one({"type": "file_regex", "path": "missing", "pattern": "x"}))

    def test_summary_graders_and_error_safety(self):
        self.assertTrue(self.run_one({"type": "no_permission_denials"}))
        self.assertFalse(self.run_one({"type": "tool_not_used", "tool": "Bash"}))
        r = graders_mod.run_graders([{"type": "file_regex", "path": "LOG.md", "pattern": "("}], self.ctx)[0]
        self.assertFalse(r["passed"])
        self.assertIn("grader error", r["explanation"])


@unittest.skipUnless(HAVE_GIT, "git is needed")
class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.plugin = runner.build_plugin_copy(runner.PLUGIN_ROOT, cls.tmp / "plugin")
        cls.market = cls.tmp / "market"  # a local marketplace: its file plus the plugin at the entry's source
        runner.build_plugin_copy(runner.PLUGIN_ROOT, cls.market / "plugins" / "spike-loop")
        (cls.market / ".claude-plugin").mkdir(parents=True)
        shutil.copy2(str(ROOT / ".claude-plugin" / "marketplace.json"), str(cls.market / ".claude-plugin"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(str(cls.tmp), ignore_errors=True)

    def test_fixtures_of_gated_skills_are_wired(self):
        # `feature` and `epic` stop unless the phase guide says `wired`. A fixture that is not wired makes the case
        # fail on the guard, not on the skill (seen in the #91 live runs).
        for path in sorted((EVALS / "cases").glob("*/*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not re.match(r"/spike-loop:(feature|epic)\b", raw["prompt"]):
                continue
            done = subprocess.run([sys.executable, str(ROOT / "plugins" / "spike-loop" / "scripts" / "phase.py"), "--root",
                                   str(EVALS / "fixtures" / raw["fixture"])], capture_output=True, text=True)
            self.assertEqual(done.stdout.splitlines()[0], "phase: wired", "%s: %s" % (path.name, done.stdout))

    def test_the_plugin_copy_holds_every_plugin_directory(self):
        # A skill reads ${CLAUDE_PLUGIN_ROOT}/templates/... and runs runner/queue.py: a directory the copy leaves out
        # makes every case that needs it fail in a way that looks like a skill bug (seen in the #91 live runs).
        real = {p.name for p in runner.PLUGIN_ROOT.iterdir() if p.is_dir() and p.name != "__pycache__"}
        self.assertEqual(real - set(runner.PLUGIN_DIRS), set())
        for name in ("templates", "runner"):
            self.assertTrue((self.plugin / name).is_dir(), name)

    def test_the_session_does_not_write_bytecode_into_the_plugin_copy(self):
        env = runner.isolated_env("/home/x", "token")
        self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")

    def run_case(self, prompt, timeout=None, **env):
        case = case_from(prompt)
        if timeout:
            case.timeout_s = timeout
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        with mock.patch.dict(os.environ, env):
            return runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                                   claude_cmd=(sys.executable, str(FAKE)), keep=True), out

    def test_turns_resume_the_session_and_are_graded_together(self):
        case = case_from("MODE:ok", turns=["change the datastore", "I agree"])
        case.graders = [
            {"name": "first_reply", "type": "turn_text_regex", "turn": 0, "pattern": "FINAL ANSWER"},
            {"name": "second_reply", "type": "turn_text_regex", "turn": 1, "pattern": "REPLY to fake: change the datastore"},
            {"name": "last_is_final", "type": "final_text_regex", "pattern": "^REPLY to fake: I agree$", "flags": "m"},
            {"name": "no_fourth_reply", "type": "turn_text_regex", "turn": 3, "pattern": "x"},
        ]
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertEqual([g["passed"] for g in r["grader_results"]], [True, True, True, False])
        self.assertEqual([t["message"] for t in r["turns"]], ["change the datastore", "I agree"])
        self.assertAlmostEqual(r["cost_usd"], 0.1)  # the conversation's total, not a sum: a resumed figure includes earlier replies
        self.assertEqual(r["final_text"], "REPLY to fake: I agree")
        argv = json.loads((Path(r["workspace_kept"]) / "ws" / "seen.json").read_text())["argv"]
        self.assertEqual(argv[argv.index("--resume") + 1], "fake")  # the last session resumed the first
        self.assertEqual(argv[argv.index("-p") + 1], "I agree")
        events = (out / "poc-log" / "basic" / "run1.events.jsonl").read_text()
        self.assertEqual(events.count('"type": "result"'), 3)

    def test_a_failed_turn_stops_the_run(self):
        case = case_from("MODE:ok", turns=["MODE:crash", "never sent"])
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        self.assertEqual(r["status"], "harness_failure")
        self.assertTrue(r["reason"].startswith("turn 1: "), r["reason"])
        self.assertEqual(len(r["turns"]), 1)
        self.assertFalse(r["passed"])

    def settings_in(self, seen):
        argv = seen["argv"]
        return json.loads(argv[argv.index("--settings") + 1])

    def test_default_case_starts_in_the_workspace_root_without_extra_directories(self):
        r, out = self.run_case("MODE:ok")
        seen = json.loads((Path(r["workspace_kept"]) / "ws" / "seen.json").read_text())
        settings = self.settings_in(seen)
        self.assertTrue(settings["permissions"]["blockReadsOutsideWorkingDirectories"])
        # Only the plugin copy is added, so its bundled scripts can run; it holds no .env (see the copy test).
        self.assertEqual(settings["permissions"]["additionalDirectories"], [str(Path(r["workspace_kept"]) / "plugin")])
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)

    def test_case_can_start_in_a_subdirectory_with_the_root_added(self):
        case = case_from("MODE:ok", fixture="poc-log-specs", cwd="sub/deep", add_root_dir=True,
                         graders=[{"type": "file_exists", "path": "poc-spec/LOG.md"}])
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        self.assertEqual(r["status"], "ok", r.get("reason"))  # the isolation check accepts a subdirectory start
        ws = Path(r["workspace_kept"]) / "ws"
        seen_path = ws / "sub" / "deep" / "seen.json"
        self.assertTrue(seen_path.is_file(), "the process did not start in sub/deep")
        self.assertFalse((ws / "seen.json").exists())
        settings = self.settings_in(json.loads(seen_path.read_text()))
        self.assertEqual(settings["permissions"]["additionalDirectories"], [str(Path(r["workspace_kept"]) / "plugin"), str(ws)])
        self.assertTrue(settings["permissions"]["blockReadsOutsideWorkingDirectories"])
        self.assertTrue(r["passed"])  # graders still look at the whole workspace

    def test_subdirectory_start_without_the_root_added_has_no_extra_directories(self):
        case = case_from("MODE:ok", fixture="poc-log-specs", cwd="sub/deep",
                         graders=[{"type": "file_exists", "path": "poc-spec/LOG.md"}])
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        settings = self.settings_in(json.loads((Path(r["workspace_kept"]) / "ws" / "sub" / "deep" / "seen.json").read_text()))
        self.assertEqual(settings["permissions"]["additionalDirectories"], [str(Path(r["workspace_kept"]) / "plugin")])

    def test_each_run_gets_its_own_plugin_copy_and_an_edit_makes_it_invalid(self):
        before = (self.plugin / "scripts" / "check-prereqs").read_bytes()
        r, out = self.run_case("MODE:editplugin")
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        self.assertEqual(r["status"], "invalid", r.get("reason"))
        self.assertIn("plugin", r["reason"])
        self.assertEqual((self.plugin / "scripts" / "check-prereqs").read_bytes(), before)
        r2, _ = self.run_case("MODE:ok")
        self.addCleanup(shutil.rmtree, r2["workspace_kept"], True)
        self.assertEqual(r2["status"], "ok", r2.get("reason"))

    def layered_case(self, commit, setup=None):
        fx = Path(tempfile.mkdtemp(dir=str(self.tmp)))
        (fx / "base").mkdir()
        (fx / "base" / "app.py").write_text("x = 1\n")
        (fx / "layer" / "poc-spec").mkdir(parents=True)
        (fx / "layer" / "poc-spec" / "POC.md").write_text("Started: 2026-01-01 12:00 | Base: {base}\n")
        (fx / "layer" / "new.py").write_text("y = 2\n")
        raw = dict(GOOD, prompt="MODE:ok", fixture="base", then={"fixture": "layer", "commit": commit},
                   graders=[{"type": "file_exists", "path": "new.py"}])
        if setup:
            raw["setup"] = setup
        case, errs = cases_mod.validate(raw, str(EVALS / "cases" / "poc-log" / "basic.json"), fx)
        self.assertTrue(case, errs)
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, fx,
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        return r, Path(r["workspace_kept"]) / "ws"

    def git_out(self, ws, *args):
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.tmp), "GIT_CONFIG_NOSYSTEM": "1"}
        return subprocess.run(["git"] + list(args), cwd=str(ws), env=env, capture_output=True, text=True).stdout.strip()

    def test_a_then_layer_sits_on_a_base_commit_with_a_fixed_sha(self):
        r1, ws1 = self.layered_case(commit=False)
        r2, ws2 = self.layered_case(commit=False)
        self.assertEqual(r1["status"], "ok", r1.get("reason"))
        self.assertRegex(r1["base"], r"^[0-9a-f]{40}$")
        self.assertEqual(r1["base"], r2["base"])  # fixed dates and content give the same sha
        self.assertEqual(self.git_out(ws1, "rev-list", "--count", "HEAD"), "1")
        self.assertIn("?? new.py", self.git_out(ws1, "status", "--porcelain"))
        self.assertEqual((ws1 / "poc-spec" / "POC.md").read_text(), "Started: 2026-01-01 12:00 | Base: %s\n" % r1["base"])
        self.assertEqual(self.git_out(ws1, "log", "-1", "--format=%cI"), "2026-01-01T00:00:00Z")

    def test_a_committed_then_layer(self):
        r, ws = self.layered_case(commit=True)
        self.assertEqual(self.git_out(ws, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(self.git_out(ws, "rev-parse", "HEAD~1"), r["base"])
        status = self.git_out(ws, "status", "--porcelain")
        self.assertNotIn("new.py", status)  # committed (the fake claude writes its own files during the run)
        self.assertNotIn("POC.md", status)

    def test_setup_commands_run_before_the_session(self):
        r, ws = self.layered_case(commit=False, setup=[["sh", "-c", "mkdir -p .venv/lib && echo ran > .venv/lib/marker"]])
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertEqual((ws / ".venv" / "lib" / "marker").read_text(), "ran\n")
        self.assertNotIn(".venv/lib/marker", r["workspace_changes"]["added"])

    def test_a_failing_setup_command_is_a_harness_failure(self):
        r, ws = self.layered_case(commit=False, setup=[["sh", "-c", "exit 3"]])
        self.assertEqual(r["status"], "harness_failure")
        self.assertIn("setup", r["reason"])

    def test_setup_commands_count_as_unsandboxed(self):
        case = case_from("x", setup=[["uv", "sync", "--frozen"]])
        self.assertIn("setup command: uv sync --frozen", runner.broad_grants(case))

    def test_then_and_setup_are_validated(self):
        for over in ({"then": "layer"}, {"then": {"fixture": "nope", "commit": False}}, {"then": {"fixture": "x"}},
                     {"setup": "uv sync"}, {"setup": [[]]}, {"setup": [["uv", 3]]}):
            raw = dict(GOOD, **over)
            case, errs = cases_mod.validate(raw, str(EVALS / "cases" / "poc-log" / "basic.json"), EVALS / "fixtures")
            self.assertIsNone(case, over)

    def test_project_runners_count_as_broad_grants(self):
        for grant in ("Bash(uv run *)", "Bash(npm exec *)", "Bash(go test *)", "Bash(poetry run *)", "Bash(timeout *)",
                      "Bash(rsync *)", "Bash(tar *)"):
            self.assertTrue(runner.broad_grants(case_from("x", allowed_tools=[grant])), grant)

    def test_plugin_copy_holds_no_secrets_file(self):
        self.assertEqual([p for p in self.plugin.rglob(".env*")], [])

    def test_plugin_copy_has_the_bundled_scripts(self):
        self.assertTrue((self.plugin / "scripts" / "check-prereqs").is_file())
        self.assertTrue((self.plugin / "scripts" / "time_check.py").is_file())

    def run_seen(self, **over):
        case = case_from("MODE:ok", **over)
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        return r, json.loads((Path(r["workspace_kept"]) / "ws" / "seen.json").read_text())

    @unittest.skipUnless(shutil.which("python3"), "python3 needed")
    def test_hide_tools_takes_the_tool_off_path(self):
        r, seen = self.run_seen()
        self.assertTrue(seen["python3_found"])
        r, seen = self.run_seen(hide_tools=["python3"])
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertFalse(seen["python3_found"])
        self.assertFalse(seen["python_found"])
        self.assertTrue(seen["git_found"])
        self.assertEqual(r["hidden_tools"], ["python3"])

    def test_hide_tools_is_validated(self):
        for bad in ("python3", [""], ["a/b"], [3]):
            raw = dict(GOOD, hide_tools=bad)
            case, errs = cases_mod.validate(raw, str(EVALS / "cases" / "poc-log" / "basic.json"), EVALS / "fixtures")
            self.assertIsNone(case, bad)
            self.assertTrue(any("hide_tools" in e for e in errs), errs)

    FAKE_GH = [["sh", "-c", "mkdir -p tools && printf '#!/bin/sh\\necho fake gh\\n' > tools/gh && chmod +x tools/gh"]]

    def test_env_reaches_the_session_with_placeholders_filled_and_nothing_else(self):
        r, seen = self.run_seen(env={"SPIKE_LOOP_INBOX": "{workspace}/inbox", "SPIKE_RUN": "{run_dir}/x", "SPIKE_PLAIN": "v"},
                                setup=[["sh", "-c", "echo \"${SPIKE_PLAIN-unset}\" > setup-env.txt"]])
        self.assertEqual(r["status"], "ok", r.get("reason"))
        run_dir = Path(r["workspace_kept"])
        self.assertEqual(seen["spike_env"], {"SPIKE_LOOP_INBOX": str(run_dir / "ws" / "inbox"),
                                             "SPIKE_RUN": str(run_dir / "x"), "SPIKE_PLAIN": "v"})
        self.assertEqual((run_dir / "ws" / "setup-env.txt").read_text(), "unset\n")  # setup does not get them
        self.assertTrue(seen["has_oauth_token"])  # the isolation variables are still there
        self.assertEqual(seen["home"], str(run_dir / "home"))

    def test_first_session_env_adds_to_the_case_env_for_that_session_only(self):
        case = case_from("MODE:ok", env={"SPIKE_BOTH": "b"}, first_session={"prompt": "MODE:ok first", "allowed_tools": [],
                                                                            "env": {"SPIKE_FIRST": "{workspace}/first"}})
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        self.assertEqual(r["status"], "ok", r.get("reason"))
        ws = Path(r["workspace_kept"]) / "ws"
        sessions = [json.loads(l) for l in (ws / "env.log").read_text().splitlines()]
        self.assertEqual([s["prompt"] for s in sessions], ["MODE:ok first", "MODE:ok"])
        self.assertEqual(sessions[0]["spike_env"], {"SPIKE_BOTH": "b", "SPIKE_FIRST": str(ws / "first")})
        self.assertEqual(sessions[1]["spike_env"], {"SPIKE_BOTH": "b"})

    def test_env_is_validated_at_load(self):
        path = str(EVALS / "cases" / "poc-log" / "basic.json")
        for bad, field in ((["A=b"], "env"), ({"lower": "x"}, "env.lower"), ({"1X": "x"}, "env.1X"), ({"A-B": "x"}, "env.A-B"),
                           ({"SPIKE_OK": 3}, "env.SPIKE_OK"), ({"PATH": "/x"}, "env.PATH"), ({"HOME": "/x"}, "env.HOME"),
                           ({"CLAUDE_CONFIG_DIR": "/x"}, "env.CLAUDE_CONFIG_DIR"), ({"XDG_CONFIG_HOME": "/x"}, "env.XDG_CONFIG_HOME"),
                           ({"CLAUDE_CODE_OAUTH_TOKEN": "t"}, "env.CLAUDE_CODE_OAUTH_TOKEN"),
                           ({"ANTHROPIC_API_KEY": "k"}, "env.ANTHROPIC_API_KEY"), ({"CLAUDE_MODEL": "m"}, "env.CLAUDE_MODEL"),
                           ({"ANTHROPIC_BASE_URL": "u"}, "env.ANTHROPIC_BASE_URL")):
            case, errs = cases_mod.validate(dict(GOOD, env=bad), path, EVALS / "fixtures")
            self.assertIsNone(case, bad)
            self.assertTrue(any("'%s'" % field in e for e in errs), (bad, errs))
        # The same rules under first_session.env, and a good case keeps its values untouched until the run.
        case, errs = cases_mod.validate(dict(GOOD, first_session={"prompt": "x", "allowed_tools": [], "env": {"CLAUDE_X": "1"}}),
                                        path, EVALS / "fixtures")
        self.assertIsNone(case)
        self.assertTrue(any("'first_session.env.CLAUDE_X'" in e for e in errs), errs)
        case, errs = cases_mod.validate(dict(GOOD, env={"SPIKE_LOOP_INBOX": "{workspace}/in", "GH_HOST": "example.test"}),
                                        path, EVALS / "fixtures")
        self.assertEqual(errs, [])
        self.assertEqual(case.env, {"SPIKE_LOOP_INBOX": "{workspace}/in", "GH_HOST": "example.test"})
        self.assertEqual(case_from("MODE:ok").env, {})

    def test_path_prepend_puts_the_directory_first_and_its_command_is_the_one_found(self):
        r, seen = self.run_seen(setup=self.FAKE_GH, path_prepend="tools")
        self.assertEqual(r["status"], "ok", r.get("reason"))
        tools = Path(r["workspace_kept"]) / "ws" / "tools"
        self.assertEqual(seen["path"].split(os.pathsep)[0], str(tools))
        self.assertEqual(seen["gh_path"], str(tools / "gh"))
        self.assertTrue(seen["git_found"])  # the rest of the PATH is still there
        self.assertEqual(r["path_prepend"], str(tools))
        self.assertEqual(subprocess.run([str(tools / "gh")], capture_output=True, text=True).stdout, "fake gh\n")

    @unittest.skipUnless(shutil.which("python3"), "python3 needed")
    def test_path_prepend_composes_with_hide_tools(self):
        r, seen = self.run_seen(setup=self.FAKE_GH, path_prepend="tools", hide_tools=["python3"])
        self.assertEqual(r["status"], "ok", r.get("reason"))
        run_dir = Path(r["workspace_kept"])
        self.assertEqual(seen["path"].split(os.pathsep), [str(run_dir / "ws" / "tools"), str(run_dir / "home" / "bin")])
        self.assertEqual(seen["gh_path"], str(run_dir / "ws" / "tools" / "gh"))
        self.assertFalse(seen["python3_found"])
        self.assertTrue(seen["git_found"])
        self.assertEqual(r["hidden_tools"], ["python3"])

    def test_path_prepend_in_a_sandbox_comes_before_the_image_path(self):
        env = runner.prepend_path({"PATH": "/host/bin"}, "/runs/x/ws/tools", object(), hidden=False)
        self.assertEqual(env, "/runs/x/ws/tools" + os.pathsep + runner.sandbox_mod.SBX_PATH)
        env = runner.prepend_path({"PATH": "/runs/x/home/bin"}, "/runs/x/ws/tools", object(), hidden=True)
        self.assertEqual(env, "/runs/x/ws/tools" + os.pathsep + "/runs/x/home/bin")
        self.assertEqual(runner.prepend_path({"PATH": "/host/bin"}, "/w/tools", None, hidden=False), "/w/tools" + os.pathsep + "/host/bin")

    def test_a_missing_path_prepend_directory_is_a_harness_failure(self):
        case = case_from("MODE:ok", path_prepend="tools")
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        self.assertEqual((r["status"], r["passed"]), ("harness_failure", False))
        self.assertIn("path_prepend", r["reason"])
        self.assertIn("tools", r["reason"])
        self.assertFalse((Path(r["workspace_kept"]) / "ws" / "seen.json").exists())  # no session was started

    def test_path_prepend_is_validated(self):
        path = str(EVALS / "cases" / "poc-log" / "basic.json")
        for bad in ("/usr/bin", "../tools", "tools/../..", " ", ["tools"], 3):
            case, errs = cases_mod.validate(dict(GOOD, path_prepend=bad), path, EVALS / "fixtures")
            self.assertIsNone(case, bad)
            self.assertTrue(any("'path_prepend'" in e for e in errs), errs)
        case, errs = cases_mod.validate(dict(GOOD, path_prepend="fake/bin"), path, EVALS / "fixtures")
        self.assertEqual(errs, [])
        self.assertEqual(case.path_prepend, "fake/bin")
        self.assertEqual(case_from("MODE:ok").path_prepend, "")

    def test_plugin_copy_has_only_plugin_dirs(self):
        top = {p.name for p in self.plugin.iterdir()}
        self.assertIn("skills", top)
        for banned in ("evals", "docs", "tests", ".env", ".git", "CLAUDE.md"):
            self.assertNotIn(banned, top)

    def test_ok_run_isolation_diff_and_grading(self):
        r, out = self.run_case("MODE:ok", SPIKE_TEST_SENTINEL="leak", SPIKE_EVALS_OAUTH_TOKEN="should-not-pass")
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertEqual(r["final_text"], "FINAL ANSWER")
        self.assertEqual(r["claude_version"], "9.9.9-fake")
        self.assertEqual(r["models"], ["fake-model"])
        self.assertIn("LOG.md", r["workspace_changes"]["modified"])
        self.assertIn("seen.json", r["workspace_changes"]["added"])
        self.assertEqual([(c["name"], c["child"]) for c in r["tool_calls"]], [("Bash", False), ("Read", True)])
        seen = json.loads((Path(r["workspace_kept"]) / "ws" / "seen.json").read_text())
        self.assertNotIn("SPIKE_TEST_SENTINEL", seen["env_names"])
        self.assertNotIn("SPIKE_EVALS_OAUTH_TOKEN", seen["env_names"])
        self.assertTrue(seen["has_oauth_token"])
        self.assertTrue(seen["home"].startswith(r["workspace_kept"]))
        self.assertNotIn("evals", seen["plugin_top_level"])
        for flag in ("--allowedTools", "--max-budget-usd", "--output-format", "--plugin-dir"):
            self.assertIn(flag, seen["argv"])
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)
        self.assertTrue((out / "poc-log" / "basic" / "run1.json").is_file())
        self.assertNotIn("dummy-token", (out / "poc-log" / "basic" / "run1.events.jsonl").read_text())

    def test_no_grants_leaves_out_allowed_tools(self):
        # An empty --allowedTools took --output-format as its value, and the session printed plain text.
        case = case_from("MODE:ok")
        case.allowed_tools = []
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        argv = json.loads((Path(r["workspace_kept"]) / "ws" / "seen.json").read_text())["argv"]
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)
        self.assertNotIn("--allowedTools", argv)
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")

    def session_argv(self, allowed_tools):
        case = case_from("MODE:ok")
        case.allowed_tools = allowed_tools
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        argv = json.loads((Path(r["workspace_kept"]) / "ws" / "seen.json").read_text())["argv"]
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)
        return argv

    def test_a_case_without_a_web_grant_has_no_web(self):
        # Like the runner (#116): a reviewer subagent fetched a docs page, which needs no grant on a
        # pre-approved host, and the network audit counted it as a breach.
        argv = self.session_argv(["Read", "Bash(git *)"])
        i = argv.index("--disallowedTools")
        self.assertEqual(argv[i + 1:i + 3], ["WebFetch", "WebSearch"])

    def test_a_web_grant_lifts_only_that_tool(self):
        argv = self.session_argv(["Read", "WebFetch(domain:example.com)"])
        i = argv.index("--disallowedTools")
        self.assertEqual(argv[i + 1], "WebSearch")
        self.assertNotIn("WebFetch", argv[i + 1:i + 2])
        self.assertNotIn("--disallowedTools", self.session_argv(["WebFetch", "WebSearch"]))

    def cold_case(self, first_prompt="MODE:remember first", first_graders=None, between=None, **first):
        raw = dict(GOOD, prompt="MODE:ok second", first_session=dict(
            {"prompt": first_prompt, "allowed_tools": ["Bash(date *)"],
             "graders": first_graders if first_graders is not None else [{"type": "file_regex", "path": "LOG.md",
                                                                          "pattern": "HMAC fake entry", "count": 1}]},
            **first))
        if between is not None:
            raw["between"] = between
        case, errs = cases_mod.validate(raw, str(EVALS / "cases" / "poc-log" / "basic.json"), EVALS / "fixtures")
        assert case, errs
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        return r, out, Path(r["workspace_kept"]) / "ws"

    def test_cold_start_runs_two_sessions_and_the_second_sees_only_files(self):
        r, out, ws = self.cold_case(between=[["cp", "LOG.md", "between.md"]])
        self.assertEqual(r["status"], "ok", r.get("reason"))
        self.assertTrue(r["passed"], r["grader_results"])
        # Both sessions ran in the same workspace, in order; the note the first left in its config is gone.
        self.assertEqual((ws / "sessions.log").read_text().splitlines(),
                         ["MODE:remember first | memo: False", "MODE:ok second | memo: False"])
        self.assertEqual((ws / "LOG.md").read_text().count("HMAC fake entry"), 2)
        # The between command ran after the first session (it copied the first session's entry).
        self.assertEqual((ws / "between.md").read_text().count("HMAC fake entry"), 1)
        self.assertEqual([g["name"] for g in r["grader_results"]], ["first: file_regex", "file_exists"])
        self.assertEqual(r["first_session"]["status"], "ok")
        self.assertIn("LOG.md", r["first_session"]["workspace_changes"]["modified"])
        self.assertNotIn("between.md", r["workspace_changes"]["added"])  # made before the graded session started
        self.assertAlmostEqual(r["cost_usd"], 0.2)
        self.assertTrue((out / "poc-log" / "basic" / "run1.first.events.jsonl").is_file())
        self.assertTrue((out / "poc-log" / "basic" / "run1.events.jsonl").is_file())

    def test_cold_start_first_session_grader_failure_skips_the_graded_session(self):
        r, _, ws = self.cold_case(first_graders=[{"type": "file_exists", "path": "nothing-here.md"}])
        self.assertEqual((r["status"], r["passed"]), ("ok", False))
        self.assertIn("graded session was not run", r["reason"])
        self.assertEqual([g["name"] for g in r["grader_results"]], ["first: file_exists"])
        self.assertEqual(len((ws / "sessions.log").read_text().splitlines()), 1)

    def test_cold_start_first_session_failure_is_a_harness_failure(self):
        r, _, ws = self.cold_case(first_prompt="MODE:crash")
        self.assertEqual((r["status"], r["passed"]), ("harness_failure", False))
        self.assertTrue(r["reason"].startswith("first session: no init or result event"), r["reason"])
        r, _, _ = self.cold_case(first_prompt="MODE:editplugin")
        self.assertEqual(r["status"], "invalid")
        self.assertIn("first session: the run changed its plugin copy", r["reason"])

    def test_cold_start_fields_are_validated_and_count_as_grants(self):
        path = str(EVALS / "cases" / "poc-log" / "basic.json")
        for over, field in (({"between": [["true"]]}, "between"),
                            ({"first_session": {"allowed_tools": []}}, "first_session.prompt"),
                            ({"first_session": {"prompt": "x", "allowed_tools": [], "model": "y"}}, "first_session.model"),
                            ({"first_session": {"prompt": "x", "allowed_tools": [], "max_cost_usd": 0.01}}, "first_session.max_cost_usd"),
                            ({"first_session": {"prompt": "x", "allowed_tools": [], "graders": [{"type": "nope"}]}},
                             "first_session.graders[0].type")):
            case, errs = cases_mod.validate(dict(GOOD, **over), path, EVALS / "fixtures")
            self.assertIsNone(case, over)
            self.assertTrue(any("'%s'" % field in e for e in errs), errs)
        case, errs = cases_mod.validate(dict(GOOD, first_session={"prompt": "x", "allowed_tools": ["Bash(*)"]},
                                             between=[["cp", "a", "b"]]), path, EVALS / "fixtures")
        self.assertEqual(errs, [])
        self.assertEqual(runner.broad_grants(case), ["Bash(*)", "between command: cp a b"])

    def test_failure_classification(self):
        for prompt, status, reason in (
            ("MODE:budget", "harness_failure", "budget_exhausted"),
            ("MODE:mcp", "invalid", "MCP servers"),
            ("MODE:badskill", "invalid", "unexpected skills"),
            ("MODE:outside", "invalid", "memory path outside"),
            ("MODE:crash", "harness_failure", "no init or result event"),  # not an isolation problem
        ):
            r, _ = self.run_case(prompt)
            self.assertEqual((r["status"], r["passed"]), (status, False), prompt)
            self.assertIn(reason, r["reason"])
            self.assertEqual(r["grader_results"], [])
            shutil.rmtree(r["workspace_kept"], ignore_errors=True)

    def test_timeout_and_stale_result_and_garbage(self):
        r, _ = self.run_case("MODE:sleep", timeout=1)
        self.assertEqual((r["status"], r["passed"]), ("harness_failure", False))
        self.assertIn("timeout", r["reason"])
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)
        r, _ = self.run_case("MODE:twores")
        self.assertEqual(r["final_text"], "FINAL ANSWER")
        self.assertEqual(r["n_result_events"], 2)
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)
        r, _ = self.run_case("MODE:garbage")
        self.assertEqual(r["non_json_lines"], 1)
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)

    def test_token_never_reaches_any_written_file(self):
        token = "dummy-token-ABCDEFGH"
        case = case_from("MODE:leak")
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, token, out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=False)
        for p in out.rglob("*"):
            if p.is_file():
                self.assertNotIn(token, p.read_text(), str(p))
        self.assertNotIn(token, json.dumps(r))
        self.assertIn("[REDACTED]", (out / "poc-log" / "basic" / "run1.json").read_text())  # it was there, then redacted

    def test_stderr_tail_is_redacted_before_it_is_cut(self):
        token = "dummy-token-ABCDEFGH"
        case = case_from("MODE:stderrleak")
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, token, out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=False)
        self.assertNotIn(token[-5:], r["stderr_tail"])
        self.assertLessEqual(len(r["stderr_tail"]), 500)

    def run_installed(self, source):
        case = case_from("MODE:ok")
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, None, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True, install_source=source)
        if r.get("workspace_kept"):
            self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        return r

    def test_installed_mode_installs_into_the_run_config_and_starts_without_plugin_dir(self):
        r = self.run_installed(str(self.market))
        self.assertEqual(r["status"], "ok", r.get("reason"))
        tmp = Path(r["workspace_kept"])
        installed = tmp / "home" / "cc" / "plugins" / "cache" / "spike-loop" / "spike-loop" / r["plugin_version"]
        self.assertTrue((installed / "scripts" / "check-prereqs").is_file())
        seen = json.loads((tmp / "ws" / "seen.json").read_text())
        self.assertNotIn("--plugin-dir", seen["argv"])  # the session finds the plugin the way a user's does
        self.assertEqual(self.settings_in(seen)["permissions"]["additionalDirectories"], [str(installed)])
        self.assertEqual(r["plugin_source"], "installed from %s at %s" % (self.market, "f" * 40))
        self.assertEqual(r["plugin_version"], runner.plugin_version(self.plugin))
        self.assertFalse((tmp / "plugin").exists())  # no local copy in this mode

    def test_installed_mode_runs_the_plugin_commands_without_the_token(self):
        r = self.run_installed(str(self.market))
        calls = (Path(r["workspace_kept"]) / "home" / "cc" / "plugins" / "fake_calls.log").read_text().splitlines()
        self.assertEqual([c.split(" | ")[0] for c in calls],
                         ["plugin marketplace add %s" % self.market, "plugin install spike-loop@spike-loop"])
        self.assertTrue(all(c.endswith("token set: False") for c in calls), calls)

    def test_installed_mode_failure_is_a_harness_failure(self):
        r = self.run_installed(str(self.tmp / "no-such-marketplace"))
        self.assertEqual((r["status"], r["passed"]), ("harness_failure", False))
        self.assertIn("plugin marketplace add", r["reason"])
        self.assertIn("Failed to add marketplace", r["reason"])

    def test_local_mode_records_its_source(self):
        r, _ = self.run_case("MODE:ok")
        self.assertEqual(r["plugin_source"], "local copy")
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)

    def test_missing_binary_is_a_harness_failure_not_an_exception(self):
        case = case_from("MODE:ok")
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=("/nonexistent/claude",), keep=False)
        self.assertEqual((r["status"], r["passed"]), ("harness_failure", False))
        self.assertIn("FileNotFoundError", r["reason"])
        self.assertTrue((out / "poc-log" / "basic" / "run1.json").is_file())

    def test_settings_flag_blocks_reads_outside_the_workspace(self):
        r, _ = self.run_case("MODE:ok")
        seen = json.loads((Path(r["workspace_kept"]) / "ws" / "seen.json").read_text())
        argv = seen["argv"]
        settings = json.loads(argv[argv.index("--settings") + 1])
        self.assertTrue(settings["permissions"]["blockReadsOutsideWorkingDirectories"])
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)

    def test_denials_are_recorded_but_do_not_fail_the_run(self):
        r, _ = self.run_case("MODE:denial")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(len(r["permission_denials"]), 1)
        summary = report_mod.summarise([r])
        self.assertEqual(summary["cases"]["poc-log/basic"]["denial_runs"], 1)
        shutil.rmtree(r["workspace_kept"], ignore_errors=True)

    def test_instruction_files_above_the_workspace_are_detected(self):
        with tempfile.TemporaryDirectory() as d:
            ws = Path(d) / "a" / "b" / "ws"
            ws.mkdir(parents=True)
            self.assertEqual(runner.check_parent_instructions(ws), [])
            (Path(d) / "a" / "CLAUDE.md").write_text("x")
            self.assertEqual(len(runner.check_parent_instructions(ws)), 1)

    def test_failing_grader_is_a_fail_not_a_harness_failure(self):
        case = case_from("MODE:nowrite", graders=[
            {"type": "file_regex", "path": "LOG.md", "pattern": r"^## \d{4}-\d{2}-\d{2} \d{2}:\d{2} ", "flags": "m", "count": 2}])
        out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(out), True)
        r = runner.run_once(case, 1, ROOT, self.plugin, "dummy-token", out, EVALS / "fixtures",
                            claude_cmd=(sys.executable, str(FAKE)), keep=True)
        self.addCleanup(shutil.rmtree, r["workspace_kept"], True)
        self.assertEqual(r["status"], "ok")  # the run was valid
        self.assertFalse(r["passed"])  # the plugin output was wrong: no entry was written
        self.assertFalse(r["grader_results"][0]["passed"])


@unittest.skipUnless(HAVE_GIT, "git is needed")
class CliTests(unittest.TestCase):
    def listed(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_eval.main(["list"] + list(argv))
        return code, [ln.split()[0] for ln in out.getvalue().splitlines() if ln.strip()], err.getvalue()

    def test_repeated_case_globs_select_the_union(self):
        # One --case kept only the last glob and a run of nine groups ran one case, with exit 0 (#112).
        _, first, _ = self.listed("--case", "refine/*")
        _, second, _ = self.listed("--case", "deps/*")
        code, both, err = self.listed("--case", "refine/*", "--case", "deps/*")
        self.assertEqual(code, 0)
        self.assertTrue(first and second)
        self.assertEqual(sorted(both), sorted(set(first) | set(second)))
        self.assertIn("selected %d cases" % len(both), err)
        self.assertNotIn("warning", err)

    def test_a_glob_that_selects_nothing_is_named(self):
        code, names, err = self.listed("--case", "deps/*", "--case", "nonesuch/*")
        self.assertEqual(code, 0)
        self.assertTrue(all(n.startswith("deps/") for n in names))
        self.assertIn("warning: --case 'nonesuch/*' selects no case", err)
        self.assertNotIn("'deps/*'", err)

    def test_one_case_glob_and_no_glob_still_work(self):
        _, one, err = self.listed("--case", "poc-log/basic")
        self.assertEqual(one, ["poc-log/basic"])
        self.assertIn("selected 1 case\n", err)
        _, everything, _ = self.listed()
        self.assertGreater(len(everything), len(one))

    def test_dry_run_and_run_report_the_selection_too(self):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            run_eval.main(["dry-run", "--case", "poc-log/basic", "--case", "nonesuch/*"])
        self.assertIn("selected 1 case", err.getvalue())
        self.assertIn("'nonesuch/*' selects no case", err.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run_eval.main(["run", "--case", "nonesuch/*"])
        self.assertEqual(code, 2)
        self.assertIn("no cases selected", err.getvalue())

    def test_dry_run_calls_nothing(self):
        boom = mock.Mock(side_effect=AssertionError("dry-run must not touch the network or start processes"))
        buf = io.StringIO()
        with mock.patch.object(socket, "socket", boom), mock.patch.object(subprocess, "Popen", boom), \
                mock.patch.object(subprocess, "run", boom), contextlib.redirect_stdout(buf):
            code = run_eval.main(["dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("poc-log/basic", buf.getvalue())
        self.assertIn("no model was called", buf.getvalue())

    def test_suite_cap_stops_part_way_and_lists_skipped(self):
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        buf = io.StringIO()
        argv = ["run", "--case", "poc-log/basic", "--runs", "3", "--suite-cap", "0.5", "--out", out,
                "--claude-cmd", "%s %s" % (sys.executable, FAKE)]
        with mock.patch.dict(os.environ, {"SPIKE_EVALS_OAUTH_TOKEN": "dummy-token"}), contextlib.redirect_stdout(buf):
            code = run_eval.main(argv)
        self.assertEqual(code, 2)  # stopped by the cap
        summary = json.loads((Path(out) / "summary.json").read_text())
        self.assertEqual(summary["cases"]["poc-log/basic"]["runs"], 2)  # 0.1 each, 1.5 x 0.25 headroom
        self.assertIn("Not run because a budget cap was reached", buf.getvalue())

    def test_installed_flag_runs_from_the_marketplace(self):
        out, tmp = tempfile.mkdtemp(), Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, out, True)
        self.addCleanup(shutil.rmtree, str(tmp), True)
        market = tmp / "market"  # the marketplace file and the plugin files only, never the repo's .env
        runner.build_plugin_copy(runner.PLUGIN_ROOT, market / "plugins" / "spike-loop")
        (market / ".claude-plugin").mkdir(parents=True)
        shutil.copy2(str(ROOT / ".claude-plugin" / "marketplace.json"), str(market / ".claude-plugin"))
        argv = ["run", "--case", "poc-log/basic", "--runs", "1", "--out", out, "--installed", str(market),
                "--claude-cmd", "%s %s" % (sys.executable, FAKE)]
        with mock.patch.dict(os.environ, {"SPIKE_EVALS_OAUTH_TOKEN": "dummy-token"}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            run_eval.main(argv)
        run = json.loads((Path(out) / "poc-log" / "basic" / "run1.json").read_text())
        self.assertEqual(run["status"], "ok", run.get("reason"))
        self.assertTrue(run["plugin_source"].startswith("installed from %s at " % market))

    def test_exact_interpreter_grant_is_narrow(self):
        self.assertEqual(runner.broad_grants(case_from("x", allowed_tools=["Bash(bash verify.sh)"])), [])
        self.assertTrue(runner.broad_grants(case_from("x", allowed_tools=["Bash(bash *)"])))
        self.assertTrue(runner.broad_grants(case_from("x", allowed_tools=["Bash(bash verify.sh *)"])))

    def test_long_tool_inputs_keep_the_script_name(self):
        cmd = 'cd "/private/var/folders/xx/' + "y" * 80 + '/ws" && python3 "/var/folders/xx/' + "z" * 60 + '/plugin/scripts/time_check.py" --root x'
        ev_line = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}}
        summary, _ = ev.summarise_events([ev_line])
        self.assertIn("time_check.py", summary["tool_calls"][0]["input"])

    def test_unsandboxed_grants_need_consent(self):
        for tool, broad in (("Bash", True), ("Bash(*)", True), ("Bash(python3 *)", True), ("Bash(sh -c *)", True),
                            ("Bash(curl *)", True), ("WebFetch", True), ("Bash(date *)", False), ("Bash(git status)", False),
                            ("Read", False)):
            got = bool(runner.broad_grants(case_from(allowed_tools=[tool])))
            self.assertEqual(got, broad, tool)

    def test_run_refuses_broad_grants_without_consent_and_starts_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "poc-log").mkdir()
            raw = dict(GOOD, allowed_tools=["Bash"])
            (Path(d) / "poc-log" / "basic.json").write_text(json.dumps(raw))
            boom = mock.Mock(side_effect=AssertionError("must not start a run"))
            err = io.StringIO()
            with mock.patch.object(run_eval, "CASES_DIR", Path(d)), mock.patch.object(runner, "run_once", boom), \
                    contextlib.redirect_stderr(err):
                self.assertEqual(run_eval.main(["run"]), 2)
            self.assertIn("--unsandboxed-ok", err.getvalue())

    def test_runs_flag_is_validated(self):
        for bad in ("0", "-1", "21", "x"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                run_eval.main(["dry-run", "--runs", bad])

    def test_unknown_cost_counts_as_the_cap_and_the_suite_stops(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "poc-log").mkdir()
            for cid in ("a", "b"):
                raw = dict(GOOD, id=cid, prompt="MODE:crash", n_runs=5)
                (Path(d) / "poc-log" / (cid + ".json")).write_text(json.dumps(raw))
            out = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, out, True)
            argv = ["run", "--suite-cap", "0.7", "--out", out, "--claude-cmd", "%s %s" % (sys.executable, FAKE)]
            buf = io.StringIO()
            with mock.patch.dict(os.environ, {"SPIKE_EVALS_OAUTH_TOKEN": "dummy-token"}), \
                    mock.patch.object(run_eval, "CASES_DIR", Path(d)), contextlib.redirect_stdout(buf):
                code = run_eval.main(argv)
            summary = json.loads((Path(out) / "summary.json").read_text())
            self.assertEqual(code, 2)
            self.assertEqual(summary["cases"]["poc-log/a"]["runs"], 2)  # no cost reported: 0.25 each, 0.375 headroom
            self.assertNotIn("poc-log/b", summary["cases"])  # the stop applies to later cases too
            self.assertIn("poc-log/b (not started)", buf.getvalue())


def result(case, passed, status="ok", stage="poc-log", denials=False):
    return {"case": case, "stage": stage, "set": "tune", "status": status, "passed": passed,
            "cost_usd": 0.01, "plugin_version": "0.1.1", "claude_version": "2.1.325", "models": ["m"],
            "permission_denials": [{"x": 1}] if denials else [], "final_text": "SECRET MODEL OUTPUT",
            "prompt": "SECRET PROMPT"}


class ReportTests(unittest.TestCase):
    def thresholds(self):
        return report_mod.load_thresholds(EVALS / "thresholds.json")

    def summary(self, spec):
        results = []
        for name, (p, f, inv, hf) in spec.items():
            results += [result(name, True)] * p + [result(name, False)] * f
            results += [result(name, False, "invalid")] * inv + [result(name, False, "harness_failure")] * hf
        return report_mod.summarise(results)

    def test_counts_exclude_invalid_and_harness_failures(self):
        s = self.summary({"poc-log/a": (2, 1, 1, 1)})
        c = s["cases"]["poc-log/a"]
        self.assertEqual((c["runs"], c["valid"], c["passes"], c["invalid"], c["harness_failures"]), (5, 3, 2, 1, 1))
        md = report_mod.to_markdown(s)
        self.assertIn("2/3", md)

    def test_report_names_the_plugin_source(self):
        installed = dict(result("poc-log/a", True), plugin_source="installed from krisfoster/poc-loop at abc")
        md = report_mod.to_markdown(report_mod.summarise([installed, result("poc-log/b", True)]))
        self.assertIn("Plugin source: installed from krisfoster/poc-loop at abc", md.splitlines()[1])
        self.assertNotIn("Plugin source", report_mod.to_markdown(report_mod.summarise([result("poc-log/b", True)])))

    def test_baseline_is_counts_only(self):
        text = json.dumps(report_mod.baseline_counts(self.summary({"poc-log/a": (3, 0, 0, 0)})))
        self.assertNotIn("SECRET", text)
        self.assertNotIn("final_text", text)
        self.assertNotIn("prompt", text)

    def test_compare_rules(self):
        base = self.summary({"poc-log/same": (3, 0, 0, 0), "poc-log/small": (3, 0, 0, 0), "poc-log/big": (3, 0, 0, 0),
                             "poc-log/up": (1, 2, 0, 0)})
        new = self.summary({"poc-log/same": (3, 0, 0, 0), "poc-log/small": (2, 1, 0, 0), "poc-log/big": (1, 2, 0, 0),
                            "poc-log/up": (3, 0, 0, 0)})
        rep = report_mod.compare(base, new, self.thresholds())
        st = {k: v["status"] for k, v in rep["cases"].items()}
        self.assertEqual(st, {"poc-log/same": "same", "poc-log/small": "rerun", "poc-log/big": "regression", "poc-log/up": "improved"})
        self.assertEqual(rep["regressions"], ["poc-log/big"])
        self.assertEqual(rep["reruns_needed"], ["poc-log/small"])

    def test_rerun_confirms_or_clears(self):
        base = self.summary({"poc-log/small": (3, 0, 0, 0)})
        new = self.summary({"poc-log/small": (2, 1, 0, 0)})
        bad = self.summary({"poc-log/small": (3, 2, 0, 0)})
        good = self.summary({"poc-log/small": (5, 0, 0, 0)})
        self.assertEqual(report_mod.compare(base, new, self.thresholds(), bad)["cases"]["poc-log/small"]["status"], "regression")
        self.assertEqual(report_mod.compare(base, new, self.thresholds(), good)["cases"]["poc-log/small"]["status"], "cleared_on_rerun")

    def test_stage_rule_needs_enough_runs(self):
        base = self.summary({"poc-log/a": (12, 0, 0, 0)})
        few = self.summary({"poc-log/a": (3, 3, 0, 0)})
        many = self.summary({"poc-log/a": (6, 6, 0, 0)})
        self.assertEqual(report_mod.compare(base, few, self.thresholds())["stages"]["poc-log"]["status"], "too_few_runs")
        rep = report_mod.compare(base, many, self.thresholds())
        self.assertEqual(rep["stages"]["poc-log"]["status"], "regression")
        self.assertIn("stage:poc-log", rep["regressions"])


    def test_incomplete_cases_do_not_pass_the_gate(self):
        base = self.summary({"poc-log/a": (3, 0, 0, 0), "poc-log/b": (3, 0, 0, 0), "poc-log/c": (3, 0, 0, 0)})
        new = self.summary({"poc-log/a": (0, 0, 0, 3), "poc-log/b": (0, 1, 0, 0)})  # a: every run a harness failure
        rep = report_mod.compare(base, new, self.thresholds())
        self.assertEqual(rep["cases"]["poc-log/a"]["status"], "unscored")
        self.assertEqual(rep["cases"]["poc-log/c"]["status"], "missing")
        self.assertEqual(rep["cases"]["poc-log/b"]["status"], "rerun")  # one failing run of one: needs a rerun, not a pass
        self.assertEqual(sorted(rep["incomplete"]), ["poc-log/a", "poc-log/b", "poc-log/c"])
        rep2 = report_mod.compare(base, new, self.thresholds(), allow_missing=True)
        self.assertEqual(sorted(rep2["incomplete"]), ["poc-log/a", "poc-log/b"])

    def test_compare_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            def write(name, spec):
                path = Path(d) / name
                path.write_text(json.dumps(report_mod.baseline_counts(self.summary(spec))))
                return str(path)
            base = write("base.json", {"poc-log/a": (3, 0, 0, 0)})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run_eval.main(["compare", base, write("same.json", {"poc-log/a": (3, 0, 0, 0)})]), 0)
                self.assertEqual(run_eval.main(["compare", base, write("bad.json", {"poc-log/a": (0, 3, 0, 0)})]), 1)
                self.assertEqual(run_eval.main(["compare", base, write("none.json", {"poc-log/a": (0, 0, 0, 3)})]), 3)
                self.assertEqual(run_eval.main(["compare", base, write("gone.json", {"poc-log/z": (3, 0, 0, 0)})]), 3)
                self.assertEqual(run_eval.main(["compare", base, write("gone.json", {"poc-log/z": (3, 0, 0, 0)}), "--allow-missing"]), 0)

    def test_stage_pool_uses_only_cases_on_both_sides(self):
        base = self.summary({"poc-log/a": (12, 0, 0, 0), "poc-log/b": (0, 12, 0, 0)})
        new = self.summary({"poc-log/a": (12, 0, 0, 0)})  # a subset run: b was not run
        rep = report_mod.compare(base, new, self.thresholds(), allow_missing=True)
        self.assertEqual(rep["stages"]["poc-log"]["status"], "ok")  # pooling over everything would have shown a rise


class CommittedTreeSafetyTests(unittest.TestCase):
    PATTERNS = [r"sk-ant-[A-Za-z0-9_-]{10,}", r"gh[pousr]_[A-Za-z0-9]{20,}", r"AKIA[0-9A-Z]{16}",
                r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"xox[baprs]-[A-Za-z0-9-]{10,}"]

    def test_no_secret_shaped_literals_in_evals_or_tests(self):
        hits = []
        for base in (EVALS, HERE):
            for p in base.rglob("*"):
                if not p.is_file() or "__pycache__" in p.parts or "results" in p.parts or p.suffix == ".pyc":
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")
                for pat in self.PATTERNS:
                    if p.name != "test_eval_harness.py" and re.search(pat, text):
                        hits.append("%s matches %s" % (p, pat))
        self.assertEqual(hits, [])

    @unittest.skipUnless(shutil.which("gitleaks"), "gitleaks is not installed")
    def test_gitleaks_clean_on_evals(self):
        r = subprocess.run(["gitleaks", "dir", str(EVALS), "--no-banner", "--redact"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
