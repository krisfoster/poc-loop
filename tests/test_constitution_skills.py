"""Contract tests for the constitution changes to the skills and agents (docs/constitutions/spec.md,
designs 4 to 6; plan 4.1), and for scripts/copy-constitution.
Run: python3 -m unittest discover -s tests
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
COPY = PLUGIN / "scripts" / "copy-constitution"
HEADER_TAIL = ("| Repo visibility: <private or public> | Language: <python, node, go or none> | Dir: <. or a subdirectory> "
               "| Base: <full sha or empty>")
CONSTITUTION_SENTENCE = ("Follow `poc-spec/CONSTITUTION.md`: use its tooling and write unit tests as you build, because "
                         "`/spike-loop:poc-harden` blocks below 80% coverage of new code.")


def read(rel):
    base = PLUGIN if rel.split("/")[0] in ("skills", "agents", "scripts", "hooks", "constitutions", ".claude-plugin") else ROOT
    return (base / rel).read_text()


def frontmatter(text):
    lines = text.splitlines()
    return lines[1:lines.index("---", 1)]


def step(text, n):
    return next(l for l in text.splitlines() if l.startswith("%d. " % n))


class PocStartTests(unittest.TestCase):
    def setUp(self):
        self.text = read("skills/poc-start/SKILL.md")

    def test_header_template_has_the_new_fields(self):
        header = next(l for l in self.text.splitlines() if l.startswith("Started: <YYYY-MM-DD HH:MM>"))
        self.assertTrue(header.endswith(HEADER_TAIL), header)

    def test_write_step_works_out_language_dir_and_base(self):
        s = step(self.text, 5)
        self.assertIn("**Language** and **Dir**", s)
        for marker in ("`pyproject.toml`", "`setup.py`", "`requirements.txt`", "`package.json`", "`go.mod`"):
            self.assertIn(marker, s)
        self.assertIn("in a non-interactive run with none known, use `none`", s)
        self.assertIn('**Base**: the full sha printed by `git -C "<root>" rev-parse HEAD`, or `empty` when that fails '
                      "because the repository has no commits.", s)

    def test_write_step_copies_the_constitution_with_the_script(self):
        s = step(self.text, 5)
        self.assertIn('run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution" <language> "<root>/poc-spec/CONSTITUTION.md"` '
                      "as a command on its own", s)
        self.assertIn("Do not install anything or create test config", s)
        fm = frontmatter(self.text)
        for rule in ("  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution *)",
                     '  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution" *)'):
            self.assertIn(rule, fm)

    def test_wiring_names_the_constitution(self):
        wiring = next(l for l in self.text.splitlines() if l.startswith("> Docs folder:"))
        self.assertTrue(wiring.endswith(CONSTITUTION_SENTENCE), wiring)
        layout = read("docs/layout/spec.md")
        self.assertIn(wiring[2:], layout)


class PocHardenTests(unittest.TestCase):
    def setUp(self):
        self.text = read("skills/poc-harden/SKILL.md")
        m = re.search(r"^## Coverage gate\n(.*?)(?=^## |\Z)", self.text, re.M | re.S)
        self.assertIsNotNone(m, "no Coverage gate section")
        self.gate = m.group(1)

    def test_both_paths_run_the_gate_before_the_review_and_packaging(self):
        for path in ("## Lean path", "## Full path"):
            part = self.text.split(path, 1)[1].split("\n## ", 1)[0]
            lines = [l for l in part.splitlines() if re.match(r"\d+\. ", l)]
            names = [re.match(r"\d+\. \*\*([^*]+)\*\*", l).group(1).rstrip(".") for l in lines]
            self.assertIn("Coverage gate", names, path)
            self.assertLess(names.index("Coverage gate"), names.index("Review"), path)
            self.assertLess(names.index("Coverage gate"), names.index("Package"), path)

    def test_gate_reads_the_header_and_skips_an_unsupported_language(self):
        self.assertIn("Read `Language`, `Dir`, `Base` and `Runner` from the header line of `<docs>/POC.md`", self.gate)
        self.assertIn("If `Language` is `none`, say `coverage not measured: no constitution for this language`", self.gate)
        self.assertIn("`- Coverage: not measured, no constitution for this language`", self.gate)

    def test_gate_base_for_an_older_poc(self):
        self.assertIn('git -C "<root>" rev-list -1 --before="<Started: date and time>" HEAD', self.gate)
        # Issue #37: headless runs asked anyway and stopped, so the step never asks. It prints, logs and continues.
        self.assertIn("print the commit it gives, and never ask the user to confirm it", self.gate)
        self.assertIn("`- Coverage base: <found commit>, the last commit before Started (no Base in the header)", self.gate)
        self.assertIn("add Base: <the right commit> to the header line", self.gate)
        self.assertIn("unless the last 15 lines of `<docs>/LOG.md` already hold a `- Coverage base:` line", self.gate)

    def test_gate_log_entries_keep_the_harden_decision(self):
        # Review of #37: harden's own Gate asks when the last Decision is not `harden`, so an entry the coverage gate
        # writes and then stops after must not make the rerun ask.
        self.assertEqual(self.gate.count("Decision `harden`"), 3)
        self.assertNotIn("ask the user to confirm it", self.gate.replace("never ask the user to confirm it", ""))

    def test_gate_checks_prerequisites_runs_quality_tests_and_measures(self):
        self.assertIn('sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" --dir "<root>/<Dir>"', self.gate)
        self.assertIn("Format check, Lint and Type check", self.gate)
        self.assertIn("`timeout 600`", self.gate)
        self.assertIn('python3 "${CLAUDE_PLUGIN_ROOT}/scripts/diff_coverage.py" --root "<root>" --dir <Dir> --base <Base>', self.gate)
        self.assertIn("--floor 80", self.gate)
        self.assertIn("one `--exclude '<glob>'` for each entry of the constitution's `Excluded:` line, each glob in single "
                      "quotes so the shell does not expand it", self.gate)
        self.assertIn("Use the runner the check names on its `runner:` line", self.gate)
        self.assertIn("If `Started:` has no time, use the start of that day.", self.gate)

    def test_gate_blocks_with_an_override_logged_at_once(self):
        for line in ("`Next: fix the format, lint or type errors, then /spike-loop:poc-harden again`",
                     "`Next: add tests until new code is at least 80% covered, then /spike-loop:poc-harden again`",
                     "`- Quality override: <tool>: <first error line>, accepted by the user`",
                     "`- Coverage override: <result line>, accepted by the user`",
                     "Append it to `<docs>/LOG.md` at once, before packaging",
                     "A non-interactive run cannot give an override, so it stops.",
                     "If any fails, show at most 20 lines of its output per tool, stop, and end with",
                     "On `below` or `unmeasured`, stop and end with",
                     "After an override, continue with the next step of the gate.",
                     "`- Coverage override: tests failing: <first failing test line>, accepted by the user`"):
            self.assertIn(line, self.gate)

    def test_gate_scripts_are_pre_approved(self):
        fm = frontmatter(self.text)
        for rule in ("  - Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/diff_coverage.py *)",
                     '  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/diff_coverage.py" *)',
                     "  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution *)",
                     '  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution" *)'):
            self.assertIn(rule, fm)

    def test_packager_is_told_about_an_override(self):
        self.assertIn("tell the packager that coverage or quality was overridden", self.gate)
        self.assertIn("If your brief says coverage or quality was overridden at harden, say so in the README's known limits.",
                      read("agents/packager.md"))


class OtherCommandTests(unittest.TestCase):
    def test_poc_build_brief_carries_the_constitution_text(self):
        s = step(read("skills/poc-build/SKILL.md"), 2)
        self.assertIn("If `poc-spec/CONSTITUTION.md` exists, put its `## Tooling` and `## Tests` sections in the brief as text", s)
        self.assertIn("write or update unit tests for the code it changes", s)

    def test_poc_help_shows_the_language_and_suggests_the_wiring(self):
        s = step(read("skills/poc-help/SKILL.md"), 3)
        self.assertIn("`Language`", s)
        self.assertIn("If `CLAUDE.md` at the repo root does not mention `CONSTITUTION.md`", s)


class CopyScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(str(self.tmp))

    def run_copy(self, *args):
        r = subprocess.run(["sh", str(COPY)] + list(args), capture_output=True, text=True,
                           env={"PATH": os.environ.get("PATH", "")})
        return r.returncode, r.stdout, r.stderr

    def version(self):
        return re.search(r'"version": "([^"]+)"', read(".claude-plugin/plugin.json")).group(1)

    def test_copies_base_and_the_language_with_a_version_line(self):
        dest = self.tmp / "poc-spec" / "CONSTITUTION.md"
        code, out, err = self.run_copy("python", str(dest))
        self.assertEqual(code, 0, out + err)
        text = dest.read_text()
        self.assertEqual(text.splitlines()[0], "<!-- From spike-loop %s. -->" % self.version())
        self.assertIn(read("constitutions/base.md"), text)
        self.assertIn(read("constitutions/python.md"), text)
        self.assertLess(text.index("# Constitution: all PoCs"), text.index("# Constitution: Python"))
        self.assertEqual(out.strip(), "wrote CONSTITUTION.md")

    def test_none_copies_only_the_base(self):
        dest = self.tmp / "CONSTITUTION.md"
        code, out, _ = self.run_copy("none", str(dest))
        self.assertEqual(code, 0)
        self.assertNotIn("# Constitution: Python", dest.read_text())
        self.assertIn("# Constitution: all PoCs", dest.read_text())

    def test_never_overwrites(self):
        dest = self.tmp / "CONSTITUTION.md"
        dest.write_text("mine\n")
        code, out, _ = self.run_copy("go", str(dest))
        self.assertEqual(code, 1)
        self.assertEqual(dest.read_text(), "mine\n")
        self.assertIn("already exists", out)

    def test_print_writes_nothing(self):
        code, out, _ = self.run_copy("--print", "node")
        self.assertEqual(code, 0)
        self.assertIn("# Constitution: Node/TypeScript", out)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_usage_errors_and_no_paths_printed(self):
        for args in ((), ("rust", str(self.tmp / "x")), ("--print",), ("python",)):
            code, out, err = self.run_copy(*args)
            self.assertEqual(code, 2, (args, out))
            self.assertNotIn(str(self.tmp), out + err)

    def test_posix_syntax(self):
        self.assertEqual(subprocess.run(["sh", "-n", str(COPY)], capture_output=True).returncode, 0)
        if shutil.which("shellcheck"):
            r = subprocess.run(["shellcheck", "-s", "sh", str(COPY)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
