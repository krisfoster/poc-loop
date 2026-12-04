"""Tests for scripts/diff_coverage.py (docs/constitutions/spec.md, design 3 and Tests 1). Real scratch git
repos, hand-written reports, and (when the tools are installed) real pytest-cov and go reports. No network.
Run: python3 -m unittest discover -s tests
"""
import ast
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
sys.path.insert(0, str(ROOT / "tests"))
import go_telemetry  # noqa: E402
SCRIPT = PLUGIN / "scripts" / "diff_coverage.py"
HAVE_GIT = shutil.which("git") is not None


def lcov(records):
    """records: {path: {line: hits}} -> LCOV text."""
    out = []
    for path, lines in records.items():
        out.append("TN:")
        out.append("SF:%s" % path)
        for n, h in sorted(lines.items()):
            out.append("DA:%d,%d" % (n, h))
        out.append("LF:%d" % len(lines))
        out.append("LH:%d" % sum(1 for h in lines.values() if h))
        out.append("end_of_record")
    return "\n".join(out) + "\n"


@unittest.skipUnless(HAVE_GIT, "git is needed")
class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.tmp), "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": str(self.tmp / "gitconfig")}
        (self.tmp / "gitconfig").write_text("[user]\n\temail = t@example.test\n\tname = t\n")
        self.git("init", "-q", "-b", "main")

    def tearDown(self):
        shutil.rmtree(str(self.tmp))

    def git(self, *args):
        r = subprocess.run(["git"] + list(args), cwd=str(self.repo), env=self.env, capture_output=True, text=True)
        if r.returncode:
            raise AssertionError("git %s: %s" % (" ".join(args), r.stderr))
        return r.stdout.strip()

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def commit(self, msg="c"):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", msg)
        return self.git("rev-parse", "HEAD")

    def run_it(self, base, report, fmt="lcov", lang="python", dir=".", extra=()):
        args = [sys.executable, str(SCRIPT), "--root", str(self.repo), "--dir", dir, "--base", base,
                "--report", report, "--format", fmt, "--lang", lang, "--floor", "80"] + list(extra)
        r = subprocess.run(args, env=self.env, capture_output=True, text=True)
        return r.returncode, r.stdout.splitlines(), r.stderr

    def result(self, *a, **k):
        code, out, err = self.run_it(*a, **k)
        self.assertEqual(err, "", err)
        return code, out


class LcovTests(Base):
    def test_ok_and_below(self):
        base = self.commit("empty base")
        self.write("app.py", "def a():\n    return 1\n\n\ndef b():\n    return 2\n")
        self.write("coverage.lcov", lcov({"app.py": {1: 1, 2: 1, 5: 1, 6: 0}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(code, 1, out)
        self.assertEqual(out[0], "coverage: 75.0% of 4 new lines covered (floor 80%): below")
        self.assertIn("app.py: 3 of 4 covered, missing 6", out)
        self.write("coverage.lcov", lcov({"app.py": {1: 1, 2: 1, 5: 1, 6: 3}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual((code, out[0]), (0, "coverage: 100.0% of 4 new lines covered (floor 80%): ok"))

    def test_boundary(self):
        base = self.commit()
        self.write("app.py", "".join("x%d = %d\n" % (i, i) for i in range(1, 1001)))
        hits = {i: (1 if i <= 799 else 0) for i in range(1, 1001)}
        self.write("coverage.lcov", lcov({"app.py": hits}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual((code, out[0]), (1, "coverage: 79.9% of 1000 new lines covered (floor 80%): below"))
        hits[800] = 1
        self.write("coverage.lcov", lcov({"app.py": hits}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual((code, out[0]), (0, "coverage: 80.0% of 1000 new lines covered (floor 80%): ok"))

    def test_almost_eighty_never_prints_as_eighty(self):
        base = self.commit()
        self.write("app.py", "".join("x%d = %d\n" % (i, i) for i in range(1, 10001)))
        hits = {i: (1 if i <= 7999 else 0) for i in range(1, 10001)}  # 79.99%
        self.write("coverage.lcov", lcov({"app.py": hits}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual((code, out[0]), (1, "coverage: 79.9% of 10000 new lines covered (floor 80%): below"))

    def test_only_changed_lines_count(self):
        self.write("app.py", "a = 1\nb = 2\nc = 3\n")
        base = self.commit()
        self.write("app.py", "a = 1\nb = 20\nc = 3\nd = 4\n")
        self.write("coverage.lcov", lcov({"app.py": {1: 0, 2: 1, 3: 0, 4: 1}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(out[0], "coverage: 100.0% of 2 new lines covered (floor 80%): ok")

    def test_committed_and_uncommitted_and_untracked_changes_all_count(self):
        base = self.commit()
        self.write("one.py", "x = 1\n")
        self.commit("committed after base")
        self.write("one.py", "x = 1\ny = 2\n")  # uncommitted change
        self.write("two.py", "z = 3\n")  # untracked
        self.write("coverage.lcov", lcov({"one.py": {1: 1, 2: 1}, "two.py": {1: 0}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(out[0], "coverage: 66.6% of 3 new lines covered (floor 80%): below")

    def test_deletion_only_and_single_line_hunks(self):
        self.write("app.py", "a = 1\nb = 2\nc = 3\nd = 4\n")
        base = self.commit()
        self.write("app.py", "a = 1\nc = 30\nd = 4\n")  # b deleted, c changed
        self.write("coverage.lcov", lcov({"app.py": {1: 1, 2: 1, 3: 1}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(out[0], "coverage: 100.0% of 1 new lines covered (floor 80%): ok")

    def test_a_renamed_file_counts_as_new(self):
        self.write("old.py", "a = 1\nb = 2\n")
        base = self.commit()
        self.git("mv", "old.py", "new.py")
        self.commit("rename")
        self.write("coverage.lcov", lcov({"new.py": {1: 1, 2: 0}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(out[0], "coverage: 50.0% of 2 new lines covered (floor 80%): below")

    def test_empty_base_counts_everything(self):
        self.write("app.py", "a = 1\nb = 2\n")
        self.write("coverage.lcov", lcov({"app.py": {1: 1, 2: 1}}))
        code, out = self.result("empty", "coverage.lcov")
        self.assertEqual(out[0], "coverage: 100.0% of 2 new lines covered (floor 80%): ok")

    def test_no_new_lines_is_none(self):
        self.write("app.py", "a = 1\n")
        base = self.commit()
        self.write("README.md", "docs only\n")
        self.write("coverage.lcov", lcov({"app.py": {1: 0}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual((code, out[0]), (0, "coverage: no new executable lines (floor 80%): none"))

    def test_relative_and_absolute_sf_paths_and_a_subdirectory(self):
        base = self.commit()
        self.write("service/app/handler.py", "a = 1\nb = 2\n")
        self.write("service/app/util.py", "c = 3\n")
        abs_util = str((self.repo / "service" / "app" / "util.py").resolve())
        self.write("service/coverage.lcov", lcov({"app/handler.py": {1: 1, 2: 1}, abs_util: {1: 1},
                                                  "/elsewhere/outside.py": {1: 0}}))
        code, out = self.result(base, "coverage.lcov", dir="service")
        self.assertEqual(out[0], "coverage: 100.0% of 3 new lines covered (floor 80%): ok")
        self.assertFalse(any("elsewhere" in l for l in out))

    def test_a_file_missing_from_the_report_counts_as_uncovered(self):
        base = self.commit()
        self.write("app.py", "a = 1\n")
        self.write("new_module.py", '"""doc"""\n# a comment\n\ndef f():\n    return 1\n')
        self.write("coverage.lcov", lcov({"app.py": {1: 1}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(code, 1)
        self.assertIn("new_module.py: 0 of 3 covered (not in the report)", out)  # docstring, def, return
        self.assertEqual(out[0], "coverage: 25.0% of 4 new lines covered (floor 80%): below")

    def test_tests_config_and_dependency_dirs_never_count(self):
        base = self.commit()
        for rel in ("tests/test_app.py", "test_x.py", "x_test.py", "conftest.py", "noxfile.py", "setup.py",
                    "vitest.config.py", "node_modules/pkg/index.py", ".venv/lib/site.py", "build/out.py",
                    "poc-spec/notes.py", "dist/a.py"):
            self.write(rel, "a = 1\n")
        self.write("app.py", "a = 1\n")
        self.write("coverage.lcov", lcov({"app.py": {1: 1}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(out[0], "coverage: 100.0% of 1 new lines covered (floor 80%): ok")
        code, out = self.result(base, "coverage.lcov", extra=["--exclude", "app.py"])
        self.assertEqual(out[0], "coverage: no new executable lines (floor 80%): none")

    def test_node_files_and_comments(self):
        base = self.commit()
        self.write("src/a.ts", "// header\nexport const a = 1;\n/* block\n   comment */\nexport const b = 2;\n")
        self.write("src/a.test.ts", "test()\n")
        self.write("src/b.spec.js", "spec()\n")
        self.write("src/__tests__/c.js", "x()\n")
        self.write("vitest.config.ts", "export default {}\n")
        self.write("coverage/lcov.info", lcov({"src/a.ts": {2: 1, 5: 0}}))
        code, out = self.result(base, "coverage/lcov.info", lang="node")
        self.assertEqual(out[0], "coverage: 50.0% of 2 new lines covered (floor 80%): below")
        self.assertIn("src/a.ts: 1 of 2 covered, missing 5", out)

    def test_user_git_config_does_not_change_the_result(self):
        base = self.commit()
        self.write("café dir/app.py", "a = 1\nb = 2\n")
        for key, value in (("diff.mnemonicPrefix", "true"), ("diff.noprefix", "true"), ("color.diff", "always"),
                           ("core.quotePath", "true"), ("diff.external", "false")):
            self.git("config", key, value)
        self.commit("unicode path")
        self.write("coverage.lcov", lcov({"café dir/app.py": {1: 1, 2: 1}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(out[0], "coverage: 100.0% of 2 new lines covered (floor 80%): ok")


    def test_mnemonic_prefix_alone_does_not_change_the_result(self):
        # Each setting on its own: together, noprefix overrides mnemonicPrefix and hides it. The file must be
        # tracked and changed after the base, because untracked files come from ls-files, which has no prefixes.
        base = self.commit()
        self.write("app.py", "a = 1\n")
        self.commit("tracked")
        self.write("app.py", "a = 1\nb = 2\n")
        self.write("coverage.lcov", lcov({"app.py": {1: 1, 2: 1}}))
        for key, value in (("diff.mnemonicPrefix", "true"), ("diff.noprefix", "true")):
            self.git("config", key, value)
            code, out = self.result(base, "coverage.lcov")
            self.assertEqual(out[0], "coverage: 100.0% of 2 new lines covered (floor 80%): ok", key)
            self.git("config", "--unset", key)


    def test_dir_spelled_with_dot_slash_or_trailing_slash(self):
        base = self.commit()
        self.write("svc/app.py", "a = 1\nb = 2\n")
        self.write("svc/coverage.lcov", lcov({"app.py": {1: 1, 2: 0}}))
        for d in ("svc", "./svc", "svc/", "./svc/"):
            code, out = self.result(base, "coverage.lcov", dir=d)
            self.assertEqual(out[0], "coverage: 50.0% of 2 new lines covered (floor 80%): below", d)

    def test_a_dir_outside_the_root_is_unmeasured(self):
        base = self.commit()
        for d in ("../elsewhere", "/tmp"):
            code, out = self.result(base, "coverage.lcov", dir=d)
            self.assertEqual(code, 1, d)
            self.assertTrue(out[0].startswith("coverage: unmeasured (--dir must be a directory inside the repo"), out[0])

    def test_build_like_names_are_excluded_only_at_the_top(self):
        base = self.commit()
        self.write("internal/coverage/calc.py", "a = 1\n")
        self.write("pkg/build/tool.py", "b = 1\n")
        self.write("build/out.py", "c = 1\n")
        self.write("coverage.lcov", lcov({"internal/coverage/calc.py": {1: 1}, "pkg/build/tool.py": {1: 1}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(out[0], "coverage: 100.0% of 2 new lines covered (floor 80%): ok")

    def test_directory_excludes_from_the_constitution(self):
        base = self.commit()
        self.write("app.py", "a = 1\n")
        self.write("scripts/one_off.py", "b = 1\n")
        self.write("coverage.lcov", lcov({"app.py": {1: 1}}))
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(out[0], "coverage: 50.0% of 2 new lines covered (floor 80%): below")
        code, out = self.result(base, "coverage.lcov", extra=["--exclude", "scripts/"])
        self.assertEqual(out[0], "coverage: 100.0% of 1 new lines covered (floor 80%): ok")

    def test_type_only_node_files_missing_from_the_report_do_not_count(self):
        base = self.commit()
        self.write("src/types.ts", "export interface User {\n  id: number;\n  name: string;\n}\nexport type Id = number;\n")
        self.write("src/types.d.ts", "declare const x: number;\n")
        self.write("src/run.ts", "export function run(): number {\n  return 1;\n}\n")
        self.write("coverage/lcov.info", lcov({"src/run.ts": {2: 1}}))
        code, out = self.result(base, "coverage/lcov.info", lang="node")
        self.assertEqual(out[0], "coverage: 100.0% of 1 new lines covered (floor 80%): ok")
        self.write("src/helper.ts", "export const twice = (n: number) => n * 2;\n")
        code, out = self.result(base, "coverage/lcov.info", lang="node")
        self.assertIn("src/helper.ts: 0 of 1 covered (not in the report)", out)

class BaseAndReportTests(Base):
    def test_base_not_found(self):
        self.write("app.py", "a = 1\n")
        self.commit()
        self.write("coverage.lcov", lcov({"app.py": {1: 1}}))
        code, out = self.result("0" * 40, "coverage.lcov")
        self.assertEqual(code, 1)
        self.assertTrue(out[0].startswith("coverage: unmeasured (base not found: "), out[0])

    def test_base_that_is_no_longer_an_ancestor(self):
        self.commit("root")
        self.git("checkout", "-q", "-b", "side")
        self.write("side.py", "s = 1\n")
        side = self.commit("side")
        self.git("checkout", "-q", "main")
        self.write("app.py", "a = 1\n")
        self.commit("main")
        self.write("coverage.lcov", lcov({"app.py": {1: 1}}))
        code, out = self.result(side, "coverage.lcov")
        self.assertEqual(code, 1)
        self.assertTrue(out[0].startswith("coverage: unmeasured (base not found: "), out[0])
        self.assertIn("not an ancestor", out[0])

    def test_missing_and_unreadable_reports(self):
        base = self.commit()
        self.write("app.py", "a = 1\n")
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual((code, out), (1, ["coverage: unmeasured (no report at coverage.lcov)"]))
        self.write("coverage.lcov", "this is not lcov\n")
        code, out = self.result(base, "coverage.lcov")
        self.assertEqual(code, 1)
        self.assertTrue(out[0].startswith("coverage: unmeasured (report could not be read"), out[0])

    def test_usage_errors(self):
        base = self.commit()
        for extra in (["--format", "cobertura"], ["--lang", "rust"]):
            args = [sys.executable, str(SCRIPT), "--root", str(self.repo), "--dir", ".", "--base", base,
                    "--report", "x", "--format", "lcov", "--lang", "python", "--floor", "80"] + extra
            r = subprocess.run(args, env=self.env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_writes_nothing_and_prints_no_absolute_path(self):
        base = self.commit()
        self.write("app.py", "a = 1\n")
        self.write("coverage.lcov", lcov({"app.py": {1: 0}}))
        before = sorted(p for p in self.repo.rglob("*") if ".git" not in p.parts)
        code, out, err = self.run_it(base, "coverage.lcov")
        after = sorted(p for p in self.repo.rglob("*") if ".git" not in p.parts)
        self.assertEqual(before, after)
        self.assertNotIn(str(self.tmp), "\n".join(out) + err)


class GoProfileTests(Base):
    MOD = "module example.test/poc\n\ngo 1.22\n"

    def test_blocks_expand_to_lines_without_blanks_or_comments(self):
        self.write("go.mod", self.MOD)
        base = self.commit()
        self.write("calc/calc.go", "package calc\n\nfunc Add(a, b int) int {\n\t// sum\n\n\treturn a + b\n}\n\n"
                                   "func Sub(a, b int) int {\n\treturn a - b\n}\n")
        for mode in ("set", "count", "atomic"):
            self.write("coverage.out", "mode: %s\nexample.test/poc/calc/calc.go:3.25,6.14 1 4\n"
                                       "example.test/poc/calc/calc.go:9.25,10.14 1 0\n" % mode)
            code, out = self.result(base, "coverage.out", fmt="gocover", lang="go")
            # Add: lines 3 and 6 (4 is a comment, 5 blank); Sub: lines 9 and 10 uncovered; 1 (package) not in a block
            self.assertEqual(out[0], "coverage: 50.0% of 4 new lines covered (floor 80%): below", mode)
            self.assertIn("calc/calc.go: 2 of 4 covered, missing 9-10", out)

    def test_nested_module_and_test_files(self):
        self.write("svc/go.mod", "module example.test/svc\n")
        base = self.commit()
        self.write("svc/api/api.go", "package api\n\nfunc Ping() string {\n\treturn \"pong\"\n}\n")
        self.write("svc/api/api_test.go", "package api\n")
        self.write("svc/api/gen.go", "// Code generated by tool. DO NOT EDIT.\npackage api\n\nvar X = 1\n")
        self.write("svc/coverage.out", "mode: set\nexample.test/svc/api/api.go:3.21,5.2 1 1\n")
        code, out = self.result(base, "coverage.out", fmt="gocover", lang="go", dir="svc")
        self.assertEqual(out[0], "coverage: 100.0% of 2 new lines covered (floor 80%): ok")  # the lone } is not counted

    def test_a_go_file_with_no_functions_missing_from_the_profile_does_not_count(self):
        self.write("go.mod", self.MOD)
        base = self.commit()
        self.write("types.go", "package poc\n\ntype Point struct {\n\tX, Y int\n}\n\nconst Limit = 10\n")
        self.write("calc.go", "package poc\n\nfunc Add(a, b int) int {\n\treturn a + b\n}\n")
        self.write("coverage.out", "mode: set\nexample.test/poc/calc.go:3.25,5.2 1 1\n")
        code, out = self.result(base, "coverage.out", fmt="gocover", lang="go")
        self.assertEqual(out[0], "coverage: 100.0% of 2 new lines covered (floor 80%): ok")

    def test_an_unmapped_profile_path_is_reported(self):
        self.write("go.mod", self.MOD)
        base = self.commit()
        self.write("a.go", "package a\n\nfunc F() {\n}\n")
        self.write("coverage.out", "mode: set\nother.test/x/a.go:3.10,4.2 1 1\n")
        code, out = self.result(base, "coverage.out", fmt="gocover", lang="go")
        self.assertIn("not mapped to a file: other.test/x/a.go", "\n".join(out))
        self.assertIn("a.go: 0 of 1 covered (not in the report)", out)  # package and } not counted


@unittest.skipUnless(HAVE_GIT, "git is needed")
class RealReportTests(Base):
    def test_real_pytest_cov_report(self):
        try:
            import pytest_cov  # noqa: F401
        except ImportError:
            self.skipTest("pytest-cov is not installed")
        base = self.commit()
        self.write("pkg/__init__.py", "")
        self.write("pkg/calc.py", "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n")
        self.write("tests/test_calc.py", "from pkg.calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n")
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "--cov=pkg", "--cov-report=lcov:coverage.lcov"],
                           cwd=str(self.repo), env=dict(self.env, PYTHONDONTWRITEBYTECODE="1"), capture_output=True,
                           text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-500:])
        code, out = self.result(base, "coverage.lcov")
        # calc.py: def add, return, def sub executed at import; return a - b not run: 3 of 4
        self.assertEqual(out[0], "coverage: 75.0% of 4 new lines covered (floor 80%): below")

    def test_real_go_profile(self):
        if not shutil.which("go"):
            self.skipTest("go is not installed")
        self.write("go.mod", "module example.test/poc\n\ngo 1.21\n")
        base = self.commit()
        self.write("calc/calc.go", "package calc\n\nfunc Add(a, b int) int {\n\treturn a + b\n}\n\n"
                                   "func Sub(a, b int) int {\n\treturn a - b\n}\n")
        self.write("calc/calc_test.go", "package calc\n\nimport \"testing\"\n\n"
                                        "func TestAdd(t *testing.T) {\n\tif Add(1, 2) != 3 {\n\t\tt.Fatal()\n\t}\n}\n")
        env = dict(self.env, GOFLAGS="-mod=mod", GOCACHE=str(self.tmp / "gocache"), GOPATH=str(self.tmp / "gopath"),
                   GOTOOLCHAIN="local")
        go_telemetry.switch_off(self.tmp)  # HOME: no telemetry child racing tearDown
        r = subprocess.run(["go", "test", "-coverprofile=coverage.out", "./..."], cwd=str(self.repo), env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-500:])
        code, out = self.result(base, "coverage.out", fmt="gocover", lang="go")
        self.assertEqual(out[0], "coverage: 50.0% of 4 new lines covered (floor 80%): below")


class ScriptTests(unittest.TestCase):
    def test_standard_library_and_python_3_9(self):
        src = SCRIPT.read_text()
        tree = ast.parse(src, feature_version=(3, 9))
        mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        mods |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        self.assertLessEqual(mods, {"argparse", "fnmatch", "math", "os", "re", "subprocess", "sys", "pathlib"})


if __name__ == "__main__":
    unittest.main()
