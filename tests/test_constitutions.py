"""Contract tests for constitutions/ (docs/constitutions/spec.md, designs 1 and 2; plan 3.1).
Run: python3 -m unittest discover -s tests
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
DIR = PLUGIN / "constitutions"
LANGS = {"python": "Python", "node": "Node/TypeScript", "go": "Go"}
FORMAT = {"python": "lcov", "node": "lcov", "go": "gocover"}
PREREQS = {"python": "uv python-test ruff mypy", "node": "node npm prettier eslint tsc", "go": "go golangci-lint"}
JOBS = ("Format check", "Lint", "Type check")
sys.path.insert(0, str(ROOT / "evals"))


def registry():
    text = (PLUGIN / "scripts" / "check-prereqs").read_text()
    names = set()
    for var in ("SYSTEM_TOOLS", "PROJECT_TOOLS"):
        names |= set(re.search(r'^%s="([^"]*)"' % var, text, re.M).group(1).split())
    return names


def read(lang):
    return (DIR / ("%s.md" % lang)).read_text()


def field(text, name):
    m = re.search(r"^%s: (.+)$" % re.escape(name), text, re.M)
    return m.group(1).strip() if m else None


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return m.group(1) if m else None


class LanguageFileTests(unittest.TestCase):
    def test_files_exist(self):
        self.assertEqual(sorted(p.stem for p in DIR.glob("*.md")), ["base", "go", "node", "python"])

    def test_fixed_structure(self):
        for lang, title in LANGS.items():
            t = read(lang)
            self.assertEqual(t.splitlines()[0], "# Constitution: %s" % title, lang)
            for f in ("Applies to", "Prerequisites"):
                self.assertTrue(field(t, f), (lang, f))
            for h in ("Tooling", "Tests", "Coverage", "Setup"):
                self.assertIsNotNone(section(t, h), (lang, h))
            self.assertIn("| Job | Tool | Command |", section(t, "Tooling"), lang)
            for job in JOBS:
                self.assertRegex(section(t, "Tooling"), r"(?m)^\| %s \| [^|]+ \| `[^`]+`" % job, (lang, job))
            self.assertIn("```", section(t, "Setup"), lang)

    def test_prerequisites_are_registry_tools(self):
        reg = registry()
        for lang in LANGS:
            tools = field(read(lang), "Prerequisites").split()
            self.assertEqual(" ".join(tools), PREREQS[lang], lang)
            self.assertLessEqual(set(tools), reg, lang)

    def test_coverage_section(self):
        for lang in LANGS:
            cov = section(read(lang), "Coverage")
            self.assertRegex(cov, r"(?m)^Report command: `[^`]+`$", lang)
            self.assertRegex(cov, r"(?m)^Report file: `[^`]+`$", lang)
            self.assertIn("Format: %s" % FORMAT[lang], cov, lang)
            self.assertIn("Floor: 80% of new or changed lines", cov, lang)
            self.assertRegex(cov, r"(?m)^Excluded: ", lang)

    def test_python_uses_uv_and_python_m_pytest(self):
        t = read("python")
        cov = section(t, "Coverage")
        self.assertIn("Report command: `uv run --locked python -m pytest --cov=. --cov-report=lcov:coverage.lcov`", cov)
        self.assertIn("Report file: `coverage.lcov`", cov)
        setup = section(t, "Setup")
        self.assertIn("uv init --bare", setup)
        self.assertIn("uv add --dev pytest pytest-cov ruff mypy", setup)
        for job in JOBS:
            cmd = re.search(r"(?m)^\| %s \| [^|]+ \| `([^`]+)`" % job, section(t, "Tooling")).group(1)
            self.assertTrue(cmd.startswith("uv run --locked "), (job, cmd))

    def test_python_is_fully_typed_and_refuses_any(self):
        t = read("python")
        cmd = re.search(r"(?m)^\| Type check \| [^|]+ \| `([^`]+)`", section(t, "Tooling")).group(1)
        self.assertEqual(cmd, "uv run --locked mypy --strict --disallow-any-explicit .")
        types = section(t, "Types")
        self.assertIsNotNone(types, "no Types section")
        self.assertIn("Every function and method, tests included, has full type annotations", types)
        self.assertIn("Do not use `Any`", types)
        self.assertIn("`# type: ignore[explicit-any]`", types)
        self.assertIn("full type annotations", section(t, "Tests"))
        self.assertIn("[[tool.mypy.overrides]]", section(t, "Setup"))

    def test_node_never_uses_bare_npx(self):
        t = read("node")
        self.assertNotRegex(t, r"\bnpx\b")
        for job in JOBS:
            cmd = re.search(r"(?m)^\| %s \| [^|]+ \| `([^`]+)`" % job, section(t, "Tooling")).group(1)
            self.assertTrue(cmd.startswith("npm exec --no -- "), (job, cmd))
        cov = section(t, "Coverage")
        self.assertIn("Report command: `npm exec --no -- vitest run --coverage --coverage.reporter=lcov`", cov)
        self.assertIn("Report file: `coverage/lcov.info`", cov)
        self.assertIn("@vitest/coverage-v8", section(t, "Setup"))
        self.assertIn("reportsDirectory", section(t, "Setup"))
        setup = section(t, "Setup")
        self.assertIn("eslint.config.mjs", setup)  # .js with import fails in a CommonJS package (checked)
        self.assertIn("npm install --save-dev vitest @vitest/coverage-v8 prettier eslint @eslint/js", setup)
        self.assertIn("typescript-eslint", setup)
        # typescript-eslint 8 declares peer typescript <6.1.0, and `typescript@latest` is 7 (#68):
        # an unpinned typescript install picks 7 and the typescript-eslint install then fails.
        installs = [l for l in setup.splitlines() if l.startswith("npm install")]
        for line in installs:
            for pkg in line.split():
                if pkg == "typescript" or pkg.startswith("typescript@"):
                    self.assertEqual(pkg, "typescript@~6.0", line)
        self.assertTrue(any("typescript@~6.0" in l for l in installs), installs)

    def test_go(self):
        t = read("go")
        cov = section(t, "Coverage")
        self.assertIn("Report command: `go test -coverprofile=coverage.out ./...`", cov)
        self.assertIn("Report file: `coverage.out`", cov)
        self.assertRegex(section(t, "Tooling"), r"(?m)^\| Format check \| gofmt \| `gofmt -l \.`")

    def test_jest_and_golangci_lint_as_checked(self):  # issue #25, run with Jest 30.5.2 and golangci-lint 2.15.0
        tooling = section(read("node"), "Tooling")
        self.assertIn("`npm exec --no -- jest --coverage --coverageReporters=lcov`, and its report file is "
                      "`coverage/lcov.info`", tooling)
        self.assertNotIn("sets no directory by default", tooling)  # Jest falls back to <rootDir>/coverage
        self.assertIn("counts a new file missing from it as uncovered", tooling)
        setup = section(read("go"), "Setup")
        self.assertIn("needs no config file", setup)
        self.assertIn("`errcheck`", setup)

    def test_tests_section_puts_the_success_check_first(self):
        for lang in LANGS:
            self.assertIn("success check", section(read(lang), "Tests"), lang)

    def test_property_tests_are_guidance_with_a_library_and_its_install(self):  # issue #27
        libs = {"python": ("Hypothesis", "uv add --dev hypothesis"),
                "node": ("fast-check", "npm install --save-dev fast-check"),
                "go": ("pgregory.net/rapid", "go get pgregory.net/rapid")}
        for lang, (lib, install) in libs.items():
            t = read(lang)
            tests = section(t, "Tests")
            self.assertRegex(tests, r"(?m)^- For code with an invariant, add a property test with ", lang)
            self.assertIn(lib, tests, lang)
            self.assertIn("Guidance, not a gate.", tests, lang)
            self.assertIn(install, section(t, "Setup"), lang)
        # The Python example is typed, as the Python Tests section asks of every test.
        self.assertIn("def test_round_trip(s: str) -> None:", section(read("python"), "Tests"))
        base = section((DIR / "base.md").read_text(), "Tests and coverage")
        self.assertIn("property test", base)
        self.assertIn("does not check it", base)

    def test_no_em_dashes(self):
        for p in DIR.glob("*.md"):
            self.assertNotIn("\u2014", p.read_text(), p.name)


class BaseFileTests(unittest.TestCase):
    def test_base_holds_the_language_free_rules(self):
        t = (DIR / "base.md").read_text()
        self.assertEqual(t.splitlines()[0], "# Constitution: all PoCs")
        for word in (".gitignore", ".env.example", "`.env`", "secret", "80%", "/spike-loop:poc-harden"):
            self.assertIn(word, t)


class ReviewerFlagTests(unittest.TestCase):
    def test_both_reviewers_flag_untested_invariants_as_minor_only(self):  # issue #27
        rubric = [l for l in (PLUGIN / "agents" / "reviewer.md").read_text().splitlines() if l.startswith("6. ")]
        self.assertEqual(len(rubric), 1)
        self.assertIn("property test", rubric[0])
        self.assertIn("one MINOR finding", rubric[0])
        self.assertIn("Never rank it higher", rubric[0])
        self.assertIn("poc-spec/CONSTITUTION.md", rubric[0])
        self.assertIn(rubric[0], (PLUGIN / "agents" / "reviewer-lite.md").read_text().splitlines())


class PluginCopyTests(unittest.TestCase):
    def test_eval_plugin_copy_includes_constitutions(self):
        from harness import runner
        self.assertIn("constitutions", runner.PLUGIN_DIRS)


if __name__ == "__main__":
    unittest.main()
