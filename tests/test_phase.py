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
from spec_lint import parse_config  # noqa: E402

AGREED_PROJECT = "# Project\n\nGoals.\n\n## Shape\nShape agreed: 2026-12-01 10:00 | Review: no findings\n- Job: API\n"
PROPOSED_PROJECT = AGREED_PROJECT.replace("Shape agreed: 2026-12-01 10:00 | Review: no findings", "Shape: proposed, not agreed")
FENCED_PROJECT = AGREED_PROJECT + "\n## Notes\n\n```\nShape: proposed, not agreed\n```\n"
AGREED_DESIGN = "# Design\n\nDesign agreed: 2026-12-01 11:00 | Review: no findings\nShape: Shape agreed: 2026-12-01 10:00\n\n## Components\n"
PROPOSED_DESIGN = AGREED_DESIGN.replace("Design agreed: 2026-12-01 11:00 | Review: no findings", "Design: proposed, not agreed")
REOPENED_DESIGN = AGREED_DESIGN.replace("Design agreed: 2026-12-01 11:00 | Review: no findings",
                                        "Design: proposed, not agreed (reopened: Data model, Interfaces)")
FENCED_DESIGN = "# Design\n\n> draft\n\n## Decisions\n\n```\nDesign agreed: 2026-12-01 11:00 | Review: no findings\n```\n"
CONSTITUTION_1 = ("# Constitution\n\n## Tooling\nVersion: 9.9.9 is a pin, not the rules header\n\n## Project rules\n\n"
                  "Version: 1.0.0 | Ratified: 2026-12-01 | Last updated: 2026-12-01 | Changes: initial\n\n### Article 1: API\nP1.1 One rule.\n")
CONSTITUTION_0 = CONSTITUTION_1.replace("Version: 1.0.0", "Version: 0.1.0")
CONSTITUTION_APPENDIX = "# Constitution\n\n## Project rules\nNo rules yet.\n\n## Appendix\nVersion: 2.0.0 | x\n"
CONSTITUTION_H3 = "# Constitution\n\n## Tooling\nVersion: 3.0.0 pin\n\n### Project rules\nVersion: 1.0.0 | x\n"
WORKFLOW = "rounds: 3\nmax_budget_usd_per_session: 4\nmax_budget_usd_per_feature: 10 # provisional\ndefault_branch: main\nallowed_commands:\n  - ./verify.sh\n"
WORKFLOW_UNSET = WORKFLOW.replace("max_budget_usd_per_feature: 10 # provisional", "max_budget_usd_per_feature: unset")
WORKFLOW_QUOTED = WORKFLOW.replace("max_budget_usd_per_session: 4", 'max_budget_usd_per_session: "4"')
WORKFLOW_NAN = WORKFLOW.replace("max_budget_usd_per_session: 4", "max_budget_usd_per_session: nan")
WORKFLOW_NEGATIVE = WORKFLOW.replace("max_budget_usd_per_feature: 10 # provisional", "max_budget_usd_per_feature: -1")
WORKFLOW_NESTED = "max_budget_usd_per_session: 4\nmax_budget_usd_per_feature: unset\nallowed_commands:\n  - uv run\n  max_budget_usd_per_feature: 7\n"
TEMPLATE = "## Goal\n"

WIRED = {"spec/PROJECT.md": AGREED_PROJECT, "spec/DESIGN.md": AGREED_DESIGN, "spec/CONSTITUTION.md": CONSTITUTION_1,
         "spec/workflow.yml": WORKFLOW, ".github/ISSUE_TEMPLATE/feature.md": TEMPLATE}


def without(files, *keys):
    return {k: v for k, v in files.items() if k not in keys}


# (name, files, labels or None, expected phase, expected next, a fragment of the because line)
CASES = [
    ("unstarted", {}, None, "unstarted", "/spike-loop:project", "spec/PROJECT.md is missing"),
    ("shaping", {"spec/PROJECT.md": PROPOSED_PROJECT}, None, "shaping", "/spike-loop:project continue the Shape", "Shape: proposed, not agreed"),
    ("shaping-no-line", {"spec/PROJECT.md": "# Project\n\n## Shape\n- Job: API\n"}, None, "shaping", "/spike-loop:project continue the Shape",
     "no Shape agreed line under ## Shape"),
    ("shaping-no-section", {"spec/PROJECT.md": "# Project\nShape agreed: 2026-12-01 10:00\n"}, None, "shaping",
     "/spike-loop:project continue the Shape", "no Shape agreed line under ## Shape"),
    ("shaped-no-design", {"spec/PROJECT.md": AGREED_PROJECT}, None, "shaped", "/spike-loop:design", "spec/DESIGN.md is missing"),
    ("shaped-proposed", {"spec/PROJECT.md": AGREED_PROJECT, "spec/DESIGN.md": PROPOSED_DESIGN}, None, "shaped", "/spike-loop:design",
     "Design: proposed, not agreed"),
    ("shaped-no-status", {"spec/PROJECT.md": AGREED_PROJECT, "spec/DESIGN.md": "# Design\n\n## Components\n"}, None, "shaped",
     "/spike-loop:design", "not a status line"),
    ("shaped-fenced-agreed", {"spec/PROJECT.md": AGREED_PROJECT, "spec/DESIGN.md": FENCED_DESIGN}, None, "shaped", "/spike-loop:design",
     "not a status line"),
    ("reopened-wired", dict(WIRED, **{"spec/DESIGN.md": REOPENED_DESIGN}), ["state:refining"], "reopened: Data model, Interfaces",
     "queue", "reopened: Data model, Interfaces"),
    ("reopened-not-wired", without(dict(WIRED, **{"spec/DESIGN.md": REOPENED_DESIGN}), ".github/ISSUE_TEMPLATE/feature.md"), None,
     "reopened: Data model, Interfaces", "/spike-loop:setup", ".github/ISSUE_TEMPLATE/feature.md is missing"),
    ("designed-no-constitution", {"spec/PROJECT.md": AGREED_PROJECT, "spec/DESIGN.md": AGREED_DESIGN}, None, "designed",
     "/spike-loop:design", "spec/CONSTITUTION.md is missing"),
    ("designed-rules-0.1.0", dict(WIRED, **{"spec/CONSTITUTION.md": CONSTITUTION_0}), None, "designed", "/spike-loop:design",
     "version 0.1.0"),
    ("designed-no-version", dict(WIRED, **{"spec/CONSTITUTION.md": "# Constitution\n\n## Project rules\nNo rules yet.\n"}), None,
     "designed", "/spike-loop:design", "no Version line"),
    ("designed-version-in-appendix", dict(WIRED, **{"spec/CONSTITUTION.md": CONSTITUTION_APPENDIX}), None, "designed",
     "/spike-loop:design", "no Version line"),
    ("designed-rules-h3", dict(WIRED, **{"spec/CONSTITUTION.md": CONSTITUTION_H3}), None, "designed", "/spike-loop:design",
     "no Version line"),
    ("designed-no-workflow", without(WIRED, "spec/workflow.yml"), None, "designed", "/spike-loop:setup", "spec/workflow.yml is missing"),
    ("designed-cap-unset", dict(WIRED, **{"spec/workflow.yml": WORKFLOW_UNSET}), None, "designed", "/spike-loop:setup",
     "max_budget_usd_per_feature is unset"),
    ("designed-both-unset", dict(WIRED, **{"spec/workflow.yml": "rounds: 3\n"}), None, "designed", "/spike-loop:setup",
     "max_budget_usd_per_session and max_budget_usd_per_feature are unset"),
    ("designed-malformed-workflow", dict(WIRED, **{"spec/workflow.yml": "max_budget_usd_per_session: [4\nmax_budget_usd_per_feature\n"}),
     None, "designed", "/spike-loop:setup", "max_budget_usd_per_feature is unset; max_budget_usd_per_session is not a number ([4)"),
    ("designed-cap-nan", dict(WIRED, **{"spec/workflow.yml": WORKFLOW_NAN}), None, "designed", "/spike-loop:setup",
     "max_budget_usd_per_session is not a positive number (nan)"),
    ("designed-cap-negative", dict(WIRED, **{"spec/workflow.yml": WORKFLOW_NEGATIVE}), None, "designed", "/spike-loop:setup",
     "max_budget_usd_per_feature is not a positive number (-1)"),
    ("designed-nested-cap-ignored", dict(WIRED, **{"spec/workflow.yml": WORKFLOW_NESTED}), None, "designed", "/spike-loop:setup",
     "max_budget_usd_per_feature is unset"),
    ("designed-no-template", without(WIRED, ".github/ISSUE_TEMPLATE/feature.md"), None, "designed", "/spike-loop:setup",
     ".github/ISSUE_TEMPLATE/feature.md is missing"),
    ("designed-no-labels", WIRED, ["bug", "feature"], "designed", "/spike-loop:setup", "no state:refining label"),
    ("designed-empty-labels", WIRED, [], "designed", "/spike-loop:setup", "no state:refining label"),
    ("wired-labels-unchecked", WIRED, None, "wired", "queue", "the labels were not checked"),
    ("wired-labels-checked", WIRED, ["state:refining", "in-progress"], "wired", "queue", "the label exists"),
    ("wired-fenced-proposed-ignored", dict(WIRED, **{"spec/PROJECT.md": FENCED_PROJECT}), None, "wired", "queue", "spec/ is agreed"),
    ("wired-quoted-cap", dict(WIRED, **{"spec/workflow.yml": WORKFLOW_QUOTED}), None, "wired", "queue", "the caps are set"),
    ("wired-bom", dict(WIRED, **{"spec/workflow.yml": "﻿" + WORKFLOW, "spec/PROJECT.md": "﻿" + AGREED_PROJECT}), None,
     "wired", "queue", "the caps are set"),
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

    def test_a_reopened_design_keeps_checking_below_it(self):
        """R.5 G1: reopened is the phase, but the missing marker below it decides next: (D49)."""
        files = without(dict(WIRED, **{"spec/DESIGN.md": REOPENED_DESIGN}), ".github/ISSUE_TEMPLATE/feature.md")
        got = phase.evaluate(lambda rel: files.get(rel), ["bug"])
        self.assertEqual(got[:2], ("reopened: Data model, Interfaces", "/spike-loop:setup"))
        self.assertIn("says reopened: Data model, Interfaces; .github/ISSUE_TEMPLATE/feature.md is missing", got[2])
        files = dict(WIRED, **{"spec/DESIGN.md": REOPENED_DESIGN})
        got = phase.evaluate(lambda rel: files.get(rel), ["bug"])
        self.assertEqual(got[:2], ("reopened: Data model, Interfaces", "/spike-loop:setup"))
        got = phase.evaluate(lambda rel: files.get(rel), ["state:refining"])
        self.assertEqual(got[:2], ("reopened: Data model, Interfaces", "queue"))

    def test_an_unreadable_file_is_named_as_such(self):
        """R.5 G8: unreadable is not missing."""
        def read(rel):
            return phase.Unreadable("not UTF-8 text") if rel == phase.PROJECT else None
        got = phase.evaluate(read)
        self.assertEqual(got[:2], ("unstarted", "/spike-loop:project"))
        self.assertEqual(got[2], "spec/PROJECT.md could not be read (not UTF-8 text)")
        files = dict(WIRED)
        files["spec/workflow.yml"] = phase.Unreadable("PermissionError")
        self.assertEqual(phase.evaluate(lambda rel: files.get(rel))[2], "spec/workflow.yml could not be read (PermissionError)")

    def test_shape_status_reads_only_the_shape_section_outside_fences(self):
        self.assertEqual(phase.shape_status(AGREED_PROJECT), "Shape agreed: 2026-12-01 10:00 | Review: no findings")
        self.assertEqual(phase.shape_status(FENCED_PROJECT), "Shape agreed: 2026-12-01 10:00 | Review: no findings")
        self.assertEqual(phase.shape_status("# P\n## Shape\n```\nShape agreed: x\n```\n- Job: API\n"), "- Job: API")
        self.assertEqual(phase.shape_status("# P\nShape agreed: x\n"), "")

    def test_design_status_is_only_the_line_after_the_title(self):
        self.assertEqual(phase.design_status(AGREED_DESIGN), "Design agreed: 2026-12-01 11:00 | Review: no findings")
        self.assertEqual(phase.design_status("﻿" + AGREED_DESIGN), "Design agreed: 2026-12-01 11:00 | Review: no findings")
        self.assertEqual(phase.design_status(FENCED_DESIGN), "")
        self.assertEqual(phase.design_status("# Design\n\nSome prose.\n\nDesign agreed: 2026-12-02 09:00 | Review: ok\n"), "")
        self.assertEqual(phase.design_status("# Design\n\n## Components\n"), "")
        self.assertEqual(phase.design_status("no title\nDesign agreed: x\n"), "")

    def test_rules_version_reads_the_project_rules_section_only(self):
        self.assertEqual(phase.rules_version(CONSTITUTION_1), (1, 0, 0))
        self.assertEqual(phase.rules_version(CONSTITUTION_0), (0, 1, 0))
        self.assertEqual(phase.rules_version(CONSTITUTION_1.replace("Version: 1.0.0", "Version: 1.2.0")), (1, 2, 0))
        self.assertIsNone(phase.rules_version("# C\n\n## Project rules\nNo rules yet.\n"))
        self.assertIsNone(phase.rules_version(CONSTITUTION_APPENDIX))
        self.assertIsNone(phase.rules_version(CONSTITUTION_H3))
        self.assertIsNone(phase.rules_version("# C\nVersion: 2.0.0 | x\n"))
        self.assertIsNone(phase.rules_version("# C\n## Project rules\n```\nVersion: 2.0.0\n```\n"))

    def test_cap_problems_use_the_shared_parser(self):
        """R.5 G5 and G6: the same parser as the runner and the queue; finite and above zero."""
        self.assertEqual(phase.cap_problems(WORKFLOW), [])
        self.assertEqual(phase.cap_problems(WORKFLOW_QUOTED), [])
        self.assertEqual(phase.cap_problems("﻿" + WORKFLOW), [])
        self.assertEqual(phase.cap_problems(WORKFLOW_UNSET), ["max_budget_usd_per_feature is unset"])
        self.assertEqual(phase.cap_problems("# only a comment: max_budget_usd_per_session: 4\n"),
                         ["max_budget_usd_per_session and max_budget_usd_per_feature are unset"])
        self.assertEqual(phase.cap_problems("max_budget_usd_per_session: 4.50\nmax_budget_usd_per_feature: 10\n"), [])
        self.assertEqual(phase.cap_problems("max_budget_usd_per_session: four\nmax_budget_usd_per_feature: 10\n"),
                         ["max_budget_usd_per_session is not a number (four)"])
        self.assertEqual(phase.cap_problems(WORKFLOW_NAN), ["max_budget_usd_per_session is not a positive number (nan)"])
        self.assertEqual(phase.cap_problems(WORKFLOW_NEGATIVE), ["max_budget_usd_per_feature is not a positive number (-1)"])
        self.assertEqual(phase.cap_problems("max_budget_usd_per_session: 0\nmax_budget_usd_per_feature: inf\n"),
                         ["max_budget_usd_per_session is not a positive number (0)", "max_budget_usd_per_feature is not a positive number (inf)"])
        # the two readers agree on every sample
        for text in (WORKFLOW, WORKFLOW_QUOTED, WORKFLOW_UNSET, WORKFLOW_NESTED, "﻿" + WORKFLOW):
            cfg = parse_config(text)
            for key in phase.CAPS:
                raw = cfg.get(key)
                try:
                    ok = isinstance(raw, str) and float(raw) > 0
                except ValueError:
                    ok = False
                self.assertEqual(ok, not any(p.startswith(key) or (" and %s" % key) in p for p in phase.cap_problems(text)), (text, key))

    def test_parse_labels(self):
        """R.5 G7: nothing usable is None (not checked), never an empty label set."""
        self.assertEqual(phase.parse_labels('[{"name": "bug"}, {"name": "state:refining"}]'), ["bug", "state:refining"])
        self.assertEqual(phase.parse_labels('["bug", "feature"]'), ["bug", "feature"])
        self.assertEqual(phase.parse_labels("bug\nstate:refining\n\n"), ["bug", "state:refining"])
        self.assertIsNone(phase.parse_labels(""))
        self.assertIsNone(phase.parse_labels("   \n"))
        self.assertIsNone(phase.parse_labels("null"))
        self.assertIsNone(phase.parse_labels("true"))
        self.assertIsNone(phase.parse_labels("[]"))
        self.assertIsNone(phase.parse_labels("[not json"))
        self.assertIsNone(phase.parse_labels('[{"id": 1}]'))
        self.assertIsNone(phase.parse_labels('[{"name": ""}]'))
        self.assertIsNone(phase.parse_labels('{"name": "bug"}'))
        self.assertIsNone(phase.parse_labels("Unauthorized: bad credentials", json_only=True))
        self.assertIsNone(phase.parse_labels("null", json_only=True))
        self.assertEqual(phase.parse_labels('[{"name": "state:refining"}]', json_only=True), ["state:refining"])


class ScriptTests(unittest.TestCase):
    """The command line: three lines, exit 0, over fixture trees."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def run_script(self, *args, env=None):
        r = subprocess.run([sys.executable, str(SCRIPT)] + list(args), capture_output=True, text=True, env=env, timeout=60)
        return r.returncode, r.stdout, r.stderr

    def wired_root(self, name="wired", files=WIRED):
        root = self.tmp / name
        root.mkdir()
        write_tree(root, files)
        return root

    def fake_gh(self, script):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        gh = bin_dir / "gh"
        gh.write_text(script)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        return dict(os.environ, PATH=os.pathsep.join([str(bin_dir), os.environ.get("PATH", "")]))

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

    def test_an_unreadable_file_is_reported_not_missing(self):
        root = self.wired_root()
        (root / "spec" / "PROJECT.md").write_bytes(b"# Project\n\xff\xfe\n")
        rc, out, _ = self.run_script("--root", str(root))
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[0], "phase: unstarted")
        self.assertIn("because: spec/PROJECT.md could not be read (not UTF-8 text)", out)

    def test_an_unreadable_or_empty_labels_file_is_not_checked_not_absent(self):
        root = self.wired_root()
        rc, out, _ = self.run_script("--root", str(root), "--labels", str(self.tmp / "missing.json"))
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[0], "phase: wired")
        self.assertIn("the labels were not checked (the labels file could not be read)", out)
        for text in ("[not json", "", "null"):
            (self.tmp / "bad.json").write_text(text)
            rc, out, _ = self.run_script("--root", str(root), "--labels", str(self.tmp / "bad.json"))
            self.assertEqual(out.splitlines()[0], "phase: wired", text)
            self.assertIn("the labels file holds no label names", out, text)

    def test_gh_labels_searches_for_the_state_label_in_the_root(self):
        """R.5 G9: one search, not a page of the list; run in the root."""
        root = self.wired_root()
        env = self.fake_gh("#!/bin/sh\npwd > '%s'\necho \"$@\" > '%s'\nprintf '[{\"name\":\"state:refining\"}]\\n'\n"
                           % (self.tmp / "cwd", self.tmp / "argv"))
        rc, out, _ = self.run_script("--root", str(root), "--gh-labels", env=env)
        self.assertEqual(rc, 0)
        self.assertEqual(out.splitlines()[0], "phase: wired")
        self.assertIn("the label exists", out)
        self.assertEqual(Path((self.tmp / "cwd").read_text().strip()).resolve(), root.resolve())
        self.assertIn("label list --search state:refining --json name", (self.tmp / "argv").read_text())

    def test_gh_labels_failures_are_not_checked_and_an_empty_list_is_absent(self):
        root = self.wired_root()
        # gh exits non-zero
        env = self.fake_gh("#!/bin/sh\necho 'not logged in' >&2\nexit 4\n")
        rc, out, _ = self.run_script("--root", str(root), "--gh-labels", env=env)
        self.assertEqual((rc, out.splitlines()[0]), (0, "phase: wired"))
        self.assertIn("gh label list failed: not logged in", out)
        # gh prints an error on stdout with exit 0
        env = self.fake_gh("#!/bin/sh\necho 'Unauthorized: bad credentials'\n")
        rc, out, _ = self.run_script("--root", str(root), "--gh-labels", env=env)
        self.assertEqual(out.splitlines()[0], "phase: wired")
        self.assertIn("not a label list", out)
        # gh prints nothing
        env = self.fake_gh("#!/bin/sh\nexit 0\n")
        rc, out, _ = self.run_script("--root", str(root), "--gh-labels", env=env)
        self.assertEqual(out.splitlines()[0], "phase: wired")
        self.assertIn("not a label list", out)
        # gh is not on PATH
        rc, out, _ = self.run_script("--root", str(root), "--gh-labels", env=dict(os.environ, PATH=str(self.tmp / "empty-bin")))
        self.assertEqual((rc, out.splitlines()[0]), (0, "phase: wired"))
        self.assertIn("gh label list could not run: FileNotFoundError", out)
        # gh says the label does not exist: that is absent
        env = self.fake_gh("#!/bin/sh\necho '[]'\n")
        rc, out, _ = self.run_script("--root", str(root), "--gh-labels", env=env)
        self.assertEqual(out.splitlines()[0], "phase: designed")
        self.assertIn("no state:refining label", out)

    def test_the_project_fixtures_have_the_phase_their_names_say(self):
        fixtures = ROOT / "evals" / "fixtures"
        expect = {"wf-project-empty": "unstarted", "wf-project-agreed": "shaped", "wf-core-spec": "designed"}
        for name, want in expect.items():
            path = fixtures / name
            with self.subTest(name):
                self.assertTrue(path.is_dir(), "fixture %s is missing" % name)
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
                # R.5 G10: a failed script still ends in one Next: line
                self.assertIn("If it printed no `phase:` line (refused, not found, or an error)", text)

    def test_poc_help_and_queue_run_the_queue_only_when_wired(self):
        help_text = self.read("poc-help")
        self.assertIn("If it is `next: queue`, run `python3 \"${CLAUDE_PLUGIN_ROOT}/runner/queue.py\" status", help_text)
        self.assertIn("Never work out the phase from the files or the queue from the issue titles yourself", help_text)
        self.assertNotIn("`Next: /spike-loop:design` when `spec/DESIGN.md` is missing", help_text)
        # R.5 G11: the python3 fallback does not point at a command that needs python3
        self.assertIn("print `Phase: not read (python3 skipped)` and end with `Next: install python3, then run /spike-loop:poc-help again`", help_text)
        queue_text = self.read("queue")
        self.assertIn("Only when it is `next: queue`, continue with step 1", queue_text)
        self.assertIn("Do not read them to work out where the project stands", queue_text)
        for text in (help_text, queue_text):
            # R.5 G1: a reopened design is reported, and the queue is still read
            self.assertIn("`phase:` line that starts `reopened:` with `next: queue` means the design is being revised while the queue runs", text)

    def test_epic_and_feature_gate_on_wired(self):
        for name in ("epic", "feature"):
            text = self.read(name)
            with self.subTest(name):
                self.assertIn("If its `phase:` line is not `phase: wired`", text)
                self.assertIn("end with `Next:` set to its `next:` line's command, or to `/spike-loop:design` when that line is `next: queue` (the design is reopened), and stop", text)
                self.assertIn("then run /spike-loop:%s again`" % name, text)
        self.assertNotIn("does not start `Design agreed:`", self.read("epic"))

    def test_runner_uses_the_guide_on_next_not_phase(self):
        text = (PLUGIN / "runner" / "runner.py").read_text(encoding="utf-8")
        self.assertIn("import phase as phase_mod", text)
        self.assertIn("phase_mod.evaluate(lambda rel: self.show(default, rel), self.repo_labels())", text)
        self.assertIn('if nxt != "queue":', text)  # R.5 G1: a reopened design does not stop the runner
        self.assertNotIn('if phase != "wired":', text)
        self.assertIn('labels/%s" % phase_mod.STATE_LABEL', text)  # R.5 G9


if __name__ == "__main__":
    unittest.main()
