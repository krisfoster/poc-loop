"""Tests for scripts/spec_lint.py (docs/async-workflow/spec.md, sections 4 and 5, Tests "Lint" and "Formats").
A correct feature and epic pass; each planted defect fails with exactly its code; the issue templates parse.
Run: python3 -m unittest tests.test_spec_lint
"""
import ast
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
SCRIPT = PLUGIN / "scripts" / "spec_lint.py"
TEMPLATES = PLUGIN / "templates"
sys.path.insert(0, str(PLUGIN / "scripts"))
import spec_lint  # noqa: E402

FEATURE = {
    "Goal": "Let the runner pick the next transition.",
    "Scope (in and out)": "In: the pick order. Out: the sandbox.",
    "Acceptance": "- `./verify.sh` prints ok\n- `python3 -m pytest tests/test_queue.py` passes\n"
                  "- Manual: run `queue.py status` and read the first line",
    "Design": "- `queue.py`: picks one transition\n- `runs.log`: one line per session",
    "Constitution rules": "P1.1\nP2.3",
    "Done when": "Running `queue.py next` on the fixture repo prints the ready feature.",
    "Questions": "none",
    "Rounds": "",
}
EPIC = {
    "Goal": "A runner that works the queue unattended.",
    "Scope": "In: queue and sessions. Out: the GitHub Action.",
    "Features": "- Pick the next transition\n- Run one session",
    "Design": "Runner, Queue",
    "Constitution rules": "P1.1",
    "Done when": "Every feature is merged.",
    "Questions": "none",
}
CONSTITUTION = "# Constitution\n\n## Project rules\n\nVersion 0.2.0\n\n- **P1.1** Every write goes through the helper.\n" \
               "P2.3: No session holds a token.\n"
DESIGN_AGREED = "# Design: runner\n\nDesign agreed: 2026-12-05 10:00 | Review: no findings\n\n## Components\n" \
                "- `queue.py`: the queue\n- runs.log: the session log\n\n## Data model\nnone\n"
DESIGN_PROPOSED = DESIGN_AGREED.replace("Design agreed: 2026-12-05 10:00 | Review: no findings",
                                        "Design: proposed, not agreed")


def body(sections):
    return "".join("## %s\n%s\n\n" % (k, v) for k, v in sections.items())


def with_section(base, name, value):
    out = dict(base)
    out[name] = value
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp))

    def write(self, name, text):
        p = self.tmp / name
        p.write_text(text)
        return str(p)

    def run_lint(self, text, *extra, stdin=False):
        args = [sys.executable, str(SCRIPT)] + list(extra)
        if stdin:
            r = subprocess.run(args, input=text, capture_output=True, text=True)
        else:
            r = subprocess.run(args + [self.write("body.md", text)], capture_output=True, text=True)
        self.assertEqual(r.stderr, "", r.stderr)
        return r.returncode, r.stdout.splitlines()

    def codes(self, out):
        return [l.split(":")[1].strip() for l in out if l.startswith("spec: ") and l != "spec: ok"]

    def assert_only(self, code, text, *extra):
        rc, out = self.run_lint(text, *extra)
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.codes(out), [code], out)
        for line in out:
            self.assertTrue(line.startswith("spec: %s: " % code), line)

    def full_args(self):
        return ["--config", str(TEMPLATES / "workflow.yml"),
                "--constitution", self.write("CONSTITUTION.md", CONSTITUTION),
                "--design", self.write("DESIGN.md", DESIGN_AGREED)]


class PassingTests(Base):
    def test_a_correct_feature_passes(self):
        rc, out = self.run_lint(body(FEATURE), *self.full_args())
        self.assertEqual((rc, out), (0, ["spec: ok"]))

    def test_a_correct_epic_passes(self):
        text = body(EPIC) + "Human decisions: none expected\n"
        rc, out = self.run_lint(text, "--kind", "epic", "--constitution", self.write("C.md", CONSTITUTION))
        self.assertEqual((rc, out), (0, ["spec: ok"]))

    def test_stdin_input(self):
        rc, out = self.run_lint(body(FEATURE), stdin=True)
        self.assertEqual((rc, out), (0, ["spec: ok"]))

    def test_an_unagreed_design_is_not_checked(self):
        text = body(with_section(FEATURE, "Design", "- `other.py`: not in the design"))
        rc, out = self.run_lint(text, "--design", self.write("DESIGN.md", DESIGN_PROPOSED))
        self.assertEqual((rc, out), (0, ["spec: ok"]))
        self.assert_only("design", text, "--design", self.write("DESIGN2.md", DESIGN_AGREED))


class HeadingTests(Base):
    def test_missing_heading(self):
        sections = dict(FEATURE)
        del sections["Constitution rules"]
        self.assert_only("headings", body(sections))

    def test_reordered_heading(self):
        order = ["Goal", "Acceptance", "Scope (in and out)", "Design", "Constitution rules", "Done when",
                 "Questions", "Rounds"]
        self.assert_only("headings", body({k: FEATURE[k] for k in order}))

    def test_extra_heading(self):
        self.assert_only("headings", body(FEATURE) + "## Notes\nmore\n")

    def test_epic_headings_apply_with_kind_epic(self):
        rc, out = self.run_lint(body(FEATURE), "--kind", "epic")
        self.assertIn("headings", self.codes(out))
        rc, out = self.run_lint(body(EPIC))
        self.assertIn("headings", self.codes(out))


class ContentTests(Base):
    def test_angle_bracket_placeholder(self):
        self.assert_only("placeholders", body(with_section(FEATURE, "Goal", "Let <the user> do <thing>.")))

    def test_todo(self):
        self.assert_only("placeholders", body(with_section(FEATURE, "Scope (in and out)", "In: TODO. Out: x.")))

    def test_path_parameters_and_rounds_are_not_placeholders(self):
        text = body(with_section(with_section(FEATURE, "Design", "- `GET /items/{id}`: one item"),
                                 "Rounds", "1. lint ok, review <none>, gate TODO"))
        rc, out = self.run_lint(text)
        self.assertEqual((rc, out), (0, ["spec: ok"]))

    def test_prose_acceptance_line(self):
        self.assert_only("acceptance", body(with_section(FEATURE, "Acceptance", "- the tests pass")))

    def test_no_acceptance_checks(self):
        self.assert_only("acceptance", body(with_section(FEATURE, "Acceptance", "")))

    def test_command_outside_the_allowlist(self):
        text = body(with_section(FEATURE, "Acceptance", "- `rm -rf /` prints nothing"))
        self.assert_only("acceptance-allowlist", text, "--config", str(TEMPLATES / "workflow.yml"))
        rc, out = self.run_lint(text)  # no config: not checked
        self.assertEqual((rc, out), (0, ["spec: ok"]))

    def test_two_word_prefixes(self):
        config = str(TEMPLATES / "workflow.yml")
        for command in ("uv run pytest -q", "npm test", "python3 -m pytest -q", "make check", "./verify.sh"):
            text = body(with_section(FEATURE, "Acceptance", "- `%s` passes" % command))
            self.assertEqual(self.run_lint(text, "--config", config)[0], 0, command)
        for command in ("uv pip install x", "npm run build", "python3 evil.py", "cd app && npm test"):
            text = body(with_section(FEATURE, "Acceptance", "- `%s` passes" % command))
            self.assert_only("acceptance-allowlist", text, "--config", config)

    def test_two_sentences_under_done_when(self):
        self.assert_only("done-when", body(with_section(FEATURE, "Done when", "It works. Tests pass.")))
        self.assert_only("done-when", body(with_section(FEATURE, "Done when", "no terminator")))

    def test_rule_id_missing_from_the_constitution(self):
        text = body(with_section(FEATURE, "Constitution rules", "P1.1\nP9.9"))
        self.assert_only("rules", text, "--constitution", self.write("C.md", CONSTITUTION))
        self.assertEqual(self.run_lint(text)[0], 0)  # no constitution: not checked

    def test_question_without_default(self):
        self.assert_only("questions", body(with_section(FEATURE, "Questions", "1. Which port?")))

    def test_a_well_formed_question_is_not_ready(self):
        text = body(with_section(FEATURE, "Questions", "1. Which port? Default: 8080"))
        rc, out = self.run_lint(text)
        self.assertEqual(out, ["spec: questions: a feature with open questions is not ready"])
        rc, out = self.run_lint(body(with_section(EPIC, "Questions", "1. Which port? Default: 8080")),
                                "--kind", "epic")
        self.assertEqual((rc, out), (0, ["spec: ok"]))

    def test_nine_checks_with_max_checks_eight(self):
        checks = "\n".join("- `./verify.sh %d` ok" % i for i in range(9))
        text = body(with_section(FEATURE, "Acceptance", checks))
        self.assert_only("size", text, "--config", str(TEMPLATES / "workflow.yml"))
        self.assert_only("size", text)  # default is 8 too
        comps = "\n".join("- `c%d.py`: part %d" % (i, i) for i in range(9))
        self.assert_only("size", body(with_section(FEATURE, "Design", comps)))


class TemplateTests(Base):
    def test_feature_template_fails_only_on_acceptance(self):
        rc, out = self.run_lint((TEMPLATES / "feature.md").read_text())
        self.assertEqual(rc, 1)
        self.assertEqual(self.codes(out), ["acceptance"], out)

    def test_epic_template_passes(self):
        rc, out = self.run_lint((TEMPLATES / "epic.md").read_text(), "--kind", "epic")
        self.assertEqual((rc, out), (0, ["spec: ok"]))

    def test_template_headings_match_the_lint(self):
        for name, expected in (("feature.md", spec_lint.FEATURE), ("epic.md", spec_lint.EPIC)):
            text = spec_lint.strip_comments((TEMPLATES / name).read_text())
            self.assertEqual(spec_lint.split_sections(text)[0], expected, name)
            self.assertIn("<!-- ", (TEMPLATES / name).read_text())
        for name in ("feature.md", "epic.md", "adr.md", "workflow.yml"):
            self.assertNotIn("\u2014", (TEMPLATES / name).read_text(), name)

    def test_read_config_parses_the_workflow_template(self):
        config = spec_lint.read_config(str(TEMPLATES / "workflow.yml"))
        self.assertEqual(config["allowed_commands"],
                         ["./verify.sh", "uv run", "npm test", "npm exec", "go test", "python3 -m pytest", "make"])
        self.assertEqual(config["max_budget_usd_per_session"], "unset")
        self.assertEqual(config["max_budget_usd_per_feature"], "unset")
        self.assertEqual(config["max_checks"], "8")
        self.assertEqual(config["customer_facing_epics"], [])
        self.assertEqual(config["deps_auto_merge"], "false")

    def test_adr_template_shape(self):
        text = (TEMPLATES / "adr.md").read_text()
        for line in ("status: proposed", "date: YYYY-MM-DD", "supersedes: none", "## Context", "## Options considered",
                     "## Decision", "## Consequences", "## Links"):
            self.assertIn(line, text)


class ScriptTests(unittest.TestCase):
    def test_standard_library_and_python_3_9(self):
        tree = ast.parse(SCRIPT.read_text(), feature_version=(3, 9))
        mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        mods |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        self.assertLessEqual(mods, {"argparse", "re", "sys", "pathlib", "typing"})
        self.assertNotIn("\u2014", SCRIPT.read_text())


if __name__ == "__main__":
    unittest.main()
