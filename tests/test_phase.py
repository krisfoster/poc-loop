"""Tests for scripts/phase.py, the phase guide (docs/async-workflow/orchestrators.md, section 3), and for the skills
and the runner that call it. No model, no network. Run: python3 -m unittest tests.test_phase
"""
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
SCRIPT = PLUGIN / "scripts" / "phase.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import phase  # noqa: E402

AGREED_PROJECT = "# Project\n\nGoals.\n\n## Shape\nShape agreed: 2026-12-01 10:00 | Review: no findings\n"
PROPOSED_PROJECT = AGREED_PROJECT.replace("Shape agreed: 2026-12-01 10:00 | Review: no findings", "Shape: proposed, not agreed")
AGREED_DESIGN = "# Design\n\nDesign agreed: 2026-12-01 11:00 | Review: no findings\nShape: Shape agreed: 2026-12-01 10:00\n\n## Components\n"
PROPOSED_DESIGN = AGREED_DESIGN.replace("Design agreed: 2026-12-01 11:00 | Review: no findings", "Design: proposed, not agreed")
REOPENED_DESIGN = AGREED_DESIGN.replace("Design agreed: 2026-12-01 11:00 | Review: no findings",
                                        "Design: proposed, not agreed (reopened: Data model, Interfaces)")
CONSTITUTION_1 = "# Constitution\n\n## Tooling\nVersion: 9.9.9 is a pin, not the rules header\n\n## Project rules\n\nVersion: 1.0.0 | Ratified: 2026-12-01 | Last updated: 2026-12-01 | Changes: initial\n\n### Article 1: API\nP1.1 One rule.\n"
CONSTITUTION_0 = CONSTITUTION_1.replace("Version: 1.0.0", "Version: 0.1.0")
WORKFLOW = "rounds: 3\nmax_budget_usd_per_session: 4\nmax_budget_usd_per_feature: 10 # provisional\ndefault_branch: main\nallowed_commands:\n  - ./verify.sh\n"
WORKFLOW_UNSET = WORKFLOW.replace("max_budget_usd_per_feature: 10 # provisional", "max_budget_usd_per_feature: unset")
TEMPLATE = "## Goal\n"

WIRED = {"spec/PROJECT.md": AGREED_PROJECT, "spec/DESIGN.md": AGREED_DESIGN, "spec/CONSTITUTION.md": CONSTITUTION_1,
         "spec/workflow.yml": WORKFLOW, ".github/ISSUE_TEMPLATE/feature.md": TEMPLATE}

# (name, files, labels or None, expected phase, expected next, a fragment of the because line)
CASES = [
    ("unstarted", {}, None, "unstarted", "/spike-loop:project", "spec/PROJECT.md is missing"),
    ("shaping", {"spec/PROJECT.md": PROPOSED_PROJECT}, None, "shaping", "/spike-loop:project continue the Shape", "Shape: proposed, not agreed"),
    ("shaping-no-line", {"spec/PROJECT.md": "# Project\n"}, None, "shaping", "/spike-loop:project continue the Shape", "no Shape agreed line"),
    ("shaped-no-design", {"spec/PROJECT.md": AGREED_PROJECT}, None, "shaped", "/spike-loop:design", "spec/DESIGN.md is missing"),
    ("shaped-proposed", {"spec/PROJECT.md": AGREED_PROJECT, "spec/DESIGN.md": PROPOSED_DESIGN}, None, "shaped", "/spike-loop:design",
     "Design: proposed, not agreed"),
    ("shaped-no-status", {"spec/PROJECT.md": AGREED_PROJECT, "spec/DESIGN.md": "# Design\n\n## Components\n"}, None, "shaped",
     "/spike-loop:design", "no status line"),
    ("reopened", dict(WIRED, **{"spec/DESIGN.md": REOPENED_DESIGN}), ["state:refining"], "reopened: Data model, Interfaces",
     "/spike-loop:design", "reopened: Data model, Interfaces"),
    ("designed-no-constitution", {"spec/PROJECT.md": AGREED_PROJECT, "spec/DESIGN.md": AGREED_DESIGN}, None, "designed",
     "/spike-loop:design", "spec/CONSTITUTION.md is missing"),
    ("designed-rules-0.1.0", dict(WIRED, **{"spec/CONSTITUTION.md": CONSTITUTION_0}), None, "designed", "/spike-loop:design",
     "version 0.1.0"),
    ("designed-no-version", dict(WIRED, **{"spec/CONSTITUTION.md": "# Constitution\n\n## Project rules\nNo rules yet.\n"}), None,
     "designed", "/spike-loop:design", "no Version line"),
    ("designed-no-workflow", {k: v for k, v in WIRED.items() if k != "spec/workflow.yml"}, None, "designed", "/spike-loop:setup",
     "spec/workflow.yml is missing"),
    ("designed-cap-unset", dict(WIRED, **{"spec/workflow.yml": WORKFLOW_UNSET}), None, "designed", "/spike-loop:setup",
     "max_budget_usd_per_feature is unset"),
    ("designed-both-unset", dict(WIRED, **{"spec/workflow.yml": "rounds: 3\n"}), None, "designed", "/spike-loop:setup",
     "max_budget_usd_per_session and max_budget_usd_per_feature is unset"),
    ("designed-malformed-workflow", dict(WIRED, **{"spec/workflow.yml": "max_budget_usd_per_session: [4\nmax_budget_usd_per_feature\n"}),
     None, "designed", "/spike-loop:setup", "is unset in spec/workflow.yml"),
    ("designed-no-template", {k: v for k, v in WIRED.items() if k != ".github/ISSUE_TEMPLATE/feature.md"}, None, "designed",
     "/spike-loop:setup", ".github/ISSUE_TEMPLATE/feature.md is missing"),
    ("designed-no-labels", WIRED, ["bug", "feature"], "designed", "/spike-loop:setup", "no state:refining label"),
    ("wired-labels-unchecked", WIRED, None, "wired", "queue", "the labels were not checked"),
    ("wired-labels-checked", WIRED, ["state:refining", "in-progress"], "wired", "queue", "the labels exist"),
]


def write_tree(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class EvaluateTests(unittest.TestCase):
    """The pure function, over in-memory trees."""

    def test_every_case(self):
        for name, files, labels, want_phase, want_next, fragment in CASES:
            with self.subTest(name):
                got = phase.evaluate(lambda rel, f=files: f.get(rel), labels)
                self.assertEqual(got[0], want_phase, got)
                self.assertEqual(got[1], want_next, got)
                self.assertIn(fragment, got[2], got)

    def test_the_first_missing_marker_wins(self):
        """A reopened design is reported before a missing template or a missing label."""
        files = {k: v for k, v in WIRED.items() if k != ".github/ISSUE_TEMPLATE/feature.md"}
        files["spec/DESIGN.md"] = REOPENED_DESIGN
        self.assertEqual(phase.evaluate(lambda rel: files.get(rel), ["bug"])[0], "reopened: Data model, Interfaces")

    def test_design_status_is_the_line_after_the_title(self):
        self.assertEqual(phase.design_status(AGREED_DESIGN), "Design agreed: 2026-12-01 11:00 | Review: no findings")
        # a prose line first, then the status further down: the fallback finds it
        text = "# Design\n\nSome prose.\n\nDesign agreed: 2026-12-02 09:00 | Review: ok\n"
        self.assertEqual(phase.design_status(text), "Design agreed: 2026-12-02 09:00 | Review: ok")
        self.assertEqual(phase.design_status("# Design\n\n## Components\n"), "")

    def test_rules_version_reads_the_project_rules_header_not_a_pin(self):
        self.assertEqual(phase.rules_version(CONSTITUTION_1), (1, 0, 0))
        self.assertEqual(phase.rules_version(CONSTITUTION_0), (0, 1, 0))
        self.assertEqual(phase.rules_version(CONSTITUTION_1.replace("Version: 1.0.0", "Version: 1.2.0")), (1, 2, 0))
        self.assertIsNone(phase.rules_version("# C\n\n## Project rules\nNo rules yet.\n"))
        # no Project rules heading: the first Version: line of the file is taken
        self.assertEqual(phase.rules_version("# C\nVersion: 2.0.0 | x\n"), (2, 0, 0))

    def test_unset_caps(self):
        self.assertEqual(phase.unset_caps(WORKFLOW), [])
        self.assertEqual(phase.unset_caps(WORKFLOW_UNSET), ["max_budget_usd_per_feature"])
        self.assertEqual(phase.unset_caps("# only a comment: max_budget_usd_per_session: 4\n"), list(phase.CAPS))
        self.assertEqual(phase.unset_caps("max_budget_usd_per_session: 4.50\nmax_budget_usd_per_feature: 10\n"), [])
        self.assertEqual(phase.unset_caps("max_budget_usd_per_session: four\nmax_budget_usd_per_feature: 10\n"), ["max_budget_usd_per_session"])

    def test_parse_labels(self):
        self.assertEqual(phase.parse_labels('[{"name": "bug"}, {"name": "state:refining"}]'), ["bug", "state:refining"])
        self.assertEqual(phase.parse_labels('["bug", "feature"]'), ["bug", "feature"])
        self.assertEqual(phase.parse_labels("bug\nstate:refining\n\n"), ["bug", "state:refining"])
        self.assertEqual(phase.parse_labels(""), [])
        self.assertIsNone(phase.parse_labels("[not json"))
        self.assertIsNone(phase.parse_labels('[{"id": 1}]'))
        self.assertIsNone(phase.parse_labels('{"name": "bug"}'))


class ScriptTests(unittest.TestCase):
    """The command line: three lines, exit 0, over fixture trees."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def run_script(self, *args, env=None):
        r = subprocess.run([sys.executable, str(SCRIPT)] + list(args), capture_output=True, text=True, env=env, timeout=60)
        return r.returncode, r.stdout, r.stderr

    def test_every_case_prints_three_lines_and_exits_0(self):
        for name, files, labels, want_phase, want_next, fragment in CASES:
            with self.subTest(name):
                root = self.tmp / name
                root.mkdir()
                write_tree(root, files)
                args = ["--root", str(root)]
                if labels is not None:
                    labels_file = self.tmp / ("%s-labels.json" % name)
                    labels_file.write_text(json.dumps([{"name": lab} for lab in labels]))
                    args += ["--labels", str(labels_file)]
                rc, out, err = self.run_script(*args)
                self.assertEqual(rc, 0, err)
                lines = out.splitlines()
                self.assertEqual(len(lines), 3, out)
                self.assertEqual(lines[0], "phase: %s" % want_phase)
                self.assertEqual(lines[1], "next: %s" % want_next)
                self.assertTrue(lines[2].startswith("because: "), out)
                self.assertIn(fragment, lines[2])
                self.assertEqual(err, "")

    def test_a_missing_root_is_unstarted(self):
        rc, out, _ = self.run_script("--root", str(self.tmp / "nowhere"))
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[0], "phase: unstarted")

    def test_an_unreadable_labels_file_is_not_checked_not_absent(self):
        root = self.tmp / "wired"
        root.mkdir()
        write_tree(root, WIRED)
        rc, out, _ = self.run_script("--root", str(root), "--labels", str(self.tmp / "missing.json"))
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[0], "phase: wired")
        self.assertIn("the labels were not checked (the labels file could not be read)", out)
        (self.tmp / "bad.json").write_text("[not json")
        rc, out, _ = self.run_script("--root", str(root), "--labels", str(self.tmp / "bad.json"))
        self.assertEqual(out.splitlines()[0], "phase: wired")
        self.assertIn("not checked", out)

    def test_gh_labels_runs_gh_in_the_root(self):
        root = self.tmp / "wired"
        root.mkdir()
        write_tree(root, WIRED)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text("#!/bin/sh\npwd > '%s'\nprintf '[{\"name\":\"state:refining\"}]\\n'\n" % (self.tmp / "cwd"))
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        env = dict(os.environ, PATH=os.pathsep.join([str(bin_dir), os.environ.get("PATH", "")]))
        rc, out, _ = self.run_script("--root", str(root), "--gh-labels", env=env)
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[0], "phase: wired")
        self.assertIn("the labels exist", out)
        self.assertEqual(Path((self.tmp / "cwd").read_text().strip()).resolve(), root.resolve())
        # gh failing: the labels are reported as not checked, never as absent
        gh.write_text("#!/bin/sh\necho 'not logged in' >&2\nexit 4\n")
        rc, out, _ = self.run_script("--root", str(root), "--gh-labels", env=env)
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[0], "phase: wired")
        self.assertIn("gh label list failed: not logged in", out)

    def test_the_project_fixtures_have_the_phase_their_names_say(self):
        fixtures = ROOT / "evals" / "fixtures"
        expect = {"wf-project-empty": "unstarted", "wf-project-agreed": "shaped", "wf-core-spec": "designed"}
        for name, want in expect.items():
            path = fixtures / name
            if not path.is_dir():
                continue
            with self.subTest(name):
                rc, out, _ = self.run_script("--root", str(path))
                self.assertEqual(rc, 0)
                self.assertEqual(out.splitlines()[0], "phase: %s" % want, out)


class CallerTests(unittest.TestCase):
    """The skills that call the guide (orchestrators.md, section 3) name it in their allowed tools and their text."""

    CALLERS = {"poc-help": "", "queue": " --gh-labels", "epic": " --gh-labels", "feature": " --gh-labels"}

    def read(self, name):
        return (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")

    def test_callers_allow_and_run_the_script(self):
        for name, flag in self.CALLERS.items():
            text = self.read(name)
            with self.subTest(name):
                for rule in ("Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/phase.py *)", 'Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phase.py" *)'):
                    self.assertIn(rule, text)
                self.assertIn('python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phase.py" --root "<root>"%s` as a command on its own' % flag, text)
                self.assertIn("`because:`", text)

    def test_poc_help_and_queue_run_the_queue_only_when_wired(self):
        help_text = self.read("poc-help")
        self.assertIn("If it is `next: queue`, run `python3 \"${CLAUDE_PLUGIN_ROOT}/runner/queue.py\" status", help_text)
        self.assertIn("Never work out the phase from the files or the queue from the issue titles yourself", help_text)
        self.assertNotIn("`Next: /spike-loop:design` when `spec/DESIGN.md` is missing", help_text)
        queue_text = self.read("queue")
        self.assertIn("Only when it is `next: queue`, continue with step 1", queue_text)
        self.assertIn("Do not read them to work out where the project stands", queue_text)

    def test_epic_and_feature_gate_on_wired(self):
        for name in ("epic", "feature"):
            text = self.read(name)
            with self.subTest(name):
                self.assertIn("If its `phase:` line is not `phase: wired`", text)
                self.assertIn("end with `Next:` set to its `next:` line's command, and stop", text)
        self.assertNotIn("does not start `Design agreed:`", self.read("epic"))

    def test_runner_imports_the_guide(self):
        text = (PLUGIN / "runner" / "runner.py").read_text(encoding="utf-8")
        self.assertIn("import phase as phase_mod", text)
        self.assertIn("phase_mod.evaluate(lambda rel: self.show(default, rel), self.repo_labels())", text)
        self.assertIn('if phase != "wired":', text)


if __name__ == "__main__":
    unittest.main()
