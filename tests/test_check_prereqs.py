"""Tests for scripts/check-prereqs (docs/prereqs/spec.md, Tests 1). No model, no network.
Run: python3 -m unittest discover -s tests
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
CHECKER = PLUGIN / "scripts" / "check-prereqs"
sys.path.insert(0, str(ROOT / "evals"))
from harness import hidepath  # noqa: E402

sys.path.insert(0, str(HERE))
import go_telemetry  # noqa: E402

SYSTEM_TOOLS = ("git", "python3", "gitleaks", "typos", "uv", "node", "npm", "go", "golangci-lint", "gh", "gh-auth", "gh-issues")
PROJECT_TOOLS = ("python-test", "ruff", "mypy", "prettier", "eslint", "tsc")
TOOLS = SYSTEM_TOOLS + PROJECT_TOOLS
INSTALL_WORDS = ("macOS", "Debian or Ubuntu", "Windows")


def commands():
    skills = [d.name for d in (PLUGIN / "skills").iterdir() if (d / "SKILL.md").is_file() and d.name != "research-protocol"]
    agents = [p.stem for p in (PLUGIN / "agents").glob("*.md")]
    return sorted(skills + agents)


class CheckerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        go_telemetry.switch_off(self.tmp)  # HOME for the checker, which runs the real go
        self.before = set(os.listdir(str(self.tmp)))

    def tearDown(self):
        shutil.rmtree(str(self.tmp))

    def run_checker(self, *args, hide=(), extra_bin=None):
        # claude is always hidden, so the gh-issues check never asks the real one; a test that wants it gives a shim.
        path = hidepath.hidden_path(str(self.tmp / ("bin%d" % len(os.listdir(str(self.tmp))))), list(hide) + ["claude"])
        if extra_bin:
            path = extra_bin + os.pathsep + path
        env = {"PATH": path, "HOME": str(self.tmp), "SECRET_PROBE_VALUE": "do-not-print-me"}
        r = subprocess.run(["sh", str(CHECKER)] + list(args), cwd=str(self.tmp), env=env,
                           capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout, r.stderr

    def fake(self, name, script):
        d = self.tmp / "fakebin"
        d.mkdir(exist_ok=True)
        p = d / name
        p.write_text("#!/bin/sh\n" + script)
        p.chmod(0o755)
        return str(d)

    @unittest.skipUnless(shutil.which("git") and shutil.which("python3"), "git and python3 needed")
    def test_all_present(self):
        code, out, _ = self.run_checker("poc-log", "git", "python3:optional")
        self.assertEqual(code, 0, out)
        lines = out.strip().splitlines()
        self.assertRegex(lines[0], r"^ok: git \d")
        self.assertRegex(lines[1], r"^ok: python3 3\.\d+")
        self.assertEqual(lines[-1], "prereqs: ok")

    def test_required_missing(self):
        code, out, _ = self.run_checker("poc-research", "git", "python3", hide=["python3"])
        self.assertEqual(code, 1, out)
        miss = [l for l in out.splitlines() if l.startswith("MISSING: ")]
        self.assertEqual(len(miss), 1, out)
        self.assertIn("python3 3.9 or later is needed by /spike-loop:poc-research", miss[0])
        for w in INSTALL_WORDS:
            self.assertIn(w, miss[0])
        self.assertTrue(miss[0].endswith("then run the command again."), miss[0])
        self.assertEqual(out.strip().splitlines()[-1], "prereqs: missing python3")

    def test_optional_missing_is_skipped(self):
        code, out, _ = self.run_checker("poc-log", "python3:optional", hide=["python3"])
        self.assertEqual(code, 0, out)
        skip = [l for l in out.splitlines() if l.startswith("skipped: ")]
        self.assertEqual(len(skip), 1, out)
        self.assertIn("/spike-loop:poc-log leaves out the time check", skip[0])
        self.assertEqual(out.strip().splitlines()[-1], "prereqs: ok")

    def claude_listing(self, *plugins):
        """A claude shim whose `plugin list --json` prints the given (id, version, enabled) entries."""
        entries = ",\n".join('  {\n    "id": "%s",\n    "version": "%s",\n    "scope": "user",\n    "enabled": %s\n  }'
                             % (i, v, "true" if e else "false") for i, v, e in plugins)
        return self.fake("claude", 'case "$*" in "plugin list --json") cat <<\'EOF\'\n[\n%s\n]\nEOF\n;; *) exit 2;; esac\n' % entries)

    def test_gh_issues_enabled_is_ok_with_its_version(self):
        shim = self.claude_listing(("docker-writing@hivemind", "1.0.0", True), ("gh-issues@claude-gh-issues", "0.2.0", True))
        code, out, _ = self.run_checker("poc-help", "gh-issues:optional", extra_bin=shim)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip().splitlines(), ["ok: gh-issues 0.2.0", "prereqs: ok"])

    def test_gh_issues_missing_disabled_or_another_plugin_is_skipped(self):
        cases = {
            "not listed": [("docker-writing@hivemind", "1.0.0", True)],
            "disabled": [("gh-issues@claude-gh-issues", "0.2.0", False)],
            "same name, other marketplace": [("gh-issues@someone-else", "9.9.9", True)],
            "enabled one follows a disabled other": [("other@m", "1.0.0", False), ("gh-issues@someone-else", "1.0.0", True)],
        }
        for label, plugins in cases.items():
            shim = self.claude_listing(*plugins)
            code, out, _ = self.run_checker("poc-help", "gh-issues:optional", extra_bin=shim)
            self.assertEqual(code, 0, (label, out))
            skip = [l for l in out.splitlines() if l.startswith("skipped: ")]
            self.assertEqual(len(skip), 1, (label, out))
            self.assertIn("the gh-issues plugin is not installed and enabled, so /spike-loop:poc-help leaves out the GitHub issues pane", skip[0])
            self.assertIn("claude plugin install gh-issues@claude-gh-issues", skip[0])
            self.assertEqual(out.strip().splitlines()[-1], "prereqs: ok")

    def test_gh_issues_without_claude_or_when_it_fails_is_skipped(self):
        code, out, _ = self.run_checker("poc-help", "gh-issues:optional")
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith("skipped: the gh-issues plugin is not installed and enabled"), out)
        failing = self.fake("claude", "exit 1\n")
        code, out, _ = self.run_checker("poc-help", "gh-issues:optional", extra_bin=failing)
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith("skipped: "), out)

    def test_gh_issues_unmarked_is_required(self):
        code, out, _ = self.run_checker("poc-help", "gh-issues")
        self.assertEqual(code, 1, out)
        self.assertEqual(out.strip().splitlines()[-1], "prereqs: missing gh-issues")

    def python_as(self, version):
        """A python3 shim that runs the checker's real check with sys.version_info set to version."""
        real = shutil.which("python3")
        v = tuple(int(x) for x in version.split("."))
        return self.fake("python3", 'exec "%s" -c "import sys; sys.version_info = %r + (\'final\', 0); '
                         'exec(sys.argv[1])" "$2"\n' % (real, v))

    @unittest.skipUnless(shutil.which("python3"), "python3 needed")
    def test_old_python_counts_as_missing(self):
        code, out, _ = self.run_checker("poc-research", "python3", hide=["python3"], extra_bin=self.python_as("3.8.10"))
        self.assertEqual(code, 1, out)
        self.assertIn("found 3.8.10", out)

    @unittest.skipUnless(shutil.which("python3"), "python3 needed")
    def test_python_3_9_is_enough(self):
        code, out, _ = self.run_checker("poc-research", "python3", hide=["python3"], extra_bin=self.python_as("3.9.0"))
        self.assertEqual(code, 0, out)
        self.assertIn("ok: python3 3.9.0", out)

    def test_windows_git_version_has_no_trailing_dot(self):
        fakebin = self.fake("git", 'echo "git version 2.45.1.windows.1"\n')
        code, out, _ = self.run_checker("poc-log", "git", hide=["git"], extra_bin=fakebin)
        self.assertEqual(out.splitlines()[0], "ok: git 2.45.1", out)

    def test_checker_keeps_lf_line_endings(self):
        self.assertNotIn(b"\r", CHECKER.read_bytes())
        attrs = (ROOT / ".gitattributes").read_text().splitlines()
        self.assertIn("plugins/spike-loop/scripts/check-prereqs text eol=lf", attrs)
        self.assertIn("*.py text eol=lf", attrs)

    def test_agent_names_read_as_agents(self):
        code, out, _ = self.run_checker("packager", "git", hide=["git"])
        self.assertEqual(code, 1, out)
        self.assertIn("needed by the packager agent for finding the repo root", out)

    def test_several_missing_are_all_listed(self):
        code, out, _ = self.run_checker("poc-harden", "git", "python3", "gitleaks:optional", "typos:optional",
                                        hide=["git", "python3", "gitleaks", "typos"])
        self.assertEqual(code, 1, out)
        self.assertEqual(out.strip().splitlines()[-1], "prereqs: missing git python3")
        self.assertEqual(len([l for l in out.splitlines() if l.startswith("skipped: ")]), 2, out)

    def test_usage_errors(self):
        for args in ((), ("poc-log",), ("poc-nope", "git"), ("poc-log", "perl"), ("poc-log", "git:sometimes")):
            code, out, _ = self.run_checker(*args)
            self.assertEqual(code, 2, (args, out))
            self.assertTrue(out.strip().splitlines()[-1].startswith("prereqs: usage error"), out)

    def test_every_command_and_tool_is_known(self):
        for cmd in commands():
            code, out, _ = self.run_checker(cmd, *["%s:optional" % t for t in SYSTEM_TOOLS], hide=list(SYSTEM_TOOLS))
            self.assertEqual(code, 0, (cmd, out))
            self.assertEqual(len([l for l in out.splitlines() if l.startswith("skipped: ")]), len(SYSTEM_TOOLS), out)

    def test_every_missing_message_has_install_steps(self):
        for tool in SYSTEM_TOOLS:
            code, out, _ = self.run_checker("poc-harden", tool, hide=list(TOOLS))
            line = next(l for l in out.splitlines() if l.startswith("MISSING: "))
            if tool == "gh-issues":  # a plugin, the same on every machine: it names the commands instead
                self.assertIn("claude plugin install gh-issues@claude-gh-issues", line)
                continue
            if tool == "gh-auth":  # a login, the same on every machine: it names the command
                self.assertIn("gh auth login", line)
                continue
            for w in INSTALL_WORDS:
                self.assertIn(w, line, (tool, line))

    def test_gh_is_probed_by_version_and_gh_auth_by_auth_status(self):
        signed_in = self.fake("gh", '[ "$1" = --version ] && { echo "gh version 2.80.0 (2026-11-01)"; exit 0; }\n[ "$1" = auth ] && exit 0\nexit 9\n')
        code, out, _ = self.run_checker("poc-help", "gh", "gh-auth", extra_bin=signed_in)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip().splitlines(), ["ok: gh 2.80.0", "ok: gh-auth", "prereqs: ok"])
        signed_out = self.fake("gh", '[ "$1" = --version ] && { echo "gh version 2.80.0"; exit 0; }\n[ "$1" = auth ] && { echo "You are not logged into any GitHub hosts" >&2; exit 1; }\nexit 9\n')
        code, out, _ = self.run_checker("poc-help", "gh", "gh-auth", extra_bin=signed_out)
        self.assertEqual(code, 1, out)
        self.assertIn("ok: gh 2.80.0", out)
        missing = [l for l in out.splitlines() if l.startswith("MISSING: ")]
        self.assertEqual(len(missing), 1)
        self.assertIn("a GitHub CLI login is needed", missing[0])
        self.assertIn("gh auth login", missing[0])
        self.assertNotIn("logged into", out)  # gh's own message, which could name an account, is never printed
        code, out, _ = self.run_checker("poc-help", "gh-auth:optional", extra_bin=signed_out)
        self.assertEqual(code, 0, out)
        self.assertIn("skipped: the GitHub CLI is not signed in", out)
        code, out, _ = self.run_checker("poc-help", "gh-auth", hide=["gh"])
        self.assertEqual(code, 1, out)
        self.assertIn("MISSING: a GitHub CLI login", out)

    def test_output_holds_no_path_or_environment_value(self):
        code, out, err = self.run_checker("poc-harden", *["%s:optional" % t for t in SYSTEM_TOOLS])
        for text in (out, err):
            self.assertNotIn(str(self.tmp), text)
            self.assertNotIn("do-not-print-me", text)
            self.assertNotIn(os.path.expanduser("~"), text)

    @unittest.skipUnless(shutil.which("go"), "go needed")
    def test_go_leaves_nothing_running_in_the_temporary_home(self):
        # With telemetry on, go starts a detached child that writes under HOME after go exits, and
        # tearDown's rmtree raced it (docs/constitutions/findings.md).
        def entries():
            return sorted(os.path.join(r, n) for r, ds, fs in os.walk(str(self.tmp)) for n in ds + fs)
        subprocess.run(["go", "version"], env={"PATH": os.environ.get("PATH", ""), "HOME": str(self.tmp)},
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
        at_exit = entries()
        time.sleep(1)
        self.assertEqual(entries(), at_exit)

    def test_writes_nothing(self):
        self.run_checker("poc-harden", "git", "python3", hide=["python3"])
        left = set(os.listdir(str(self.tmp))) - self.before
        self.assertTrue(all(n.startswith("bin") or n == "fakebin" for n in left), left)

    def test_posix_syntax(self):
        r = subprocess.run(["sh", "-n", str(CHECKER)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        if shutil.which("shellcheck"):
            r = subprocess.run(["shellcheck", "-s", "sh", str(CHECKER)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_known_commands_match_the_repo(self):
        text = CHECKER.read_text()
        listed = re.search(r'^COMMANDS="([^"]*)"', text, re.M)
        self.assertTrue(listed, "COMMANDS line")
        self.assertEqual(sorted(listed.group(1).split()), commands())


class ProjectToolTests(unittest.TestCase):
    """Language tools for the coverage gate (docs/constitutions/spec.md, design 7): system tools with a
    version, and project tools checked through the project's runner, never the system interpreter."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        self.bin = self.tmp / "fakebin"
        self.bin.mkdir()
        # A runner passes the rest of its arguments on, and notes that it ran.
        self.fake("uv", '[ "$1" = --version ] && { echo "uv 0.13.9 (Homebrew)"; exit 0; }\necho uv >> "$PWD/.runner-log"\n[ "$1" = run ] && [ "$2" = --no-sync ] || exit 9\nshift 2\nexec "$@"\n')
        self.fake("poetry", 'echo poetry >> "$PWD/.runner-log"\n[ "$1" = run ] || exit 9\nshift\nexec "$@"\n')
        # Project tools answer only when the project says they are installed.
        self.fake("python", '[ -f "$PWD/.has-python-test" ]\n')
        for tool in ("ruff", "mypy"):
            self.fake(tool, '[ -f "$PWD/.has-%s" ] && echo "%s 1.2.3"\n' % (tool, tool))
        self.fake("npm", '[ "$1" = --version ] && { echo 11.4.0; exit 0; }\n[ "$1" = exec ] && [ "$2" = --no ] && [ "$3" = -- ] || exit 9\n'
                         'tool=$4\nshift 4\n[ -x "$PWD/node_modules/.bin/$tool" ] || exit 1\n'
                         'exec "$PWD/node_modules/.bin/$tool" "$@"\n')
        self.fake("node", 'echo v24.1.0\n')
        self.fake("go", 'echo "go version go1.27.4 darwin/arm64"\n')
        self.fake("golangci-lint", 'echo "golangci-lint has version 2.15.0 built with go1.27"\n')

    def tearDown(self):
        shutil.rmtree(str(self.tmp))

    def fake(self, name, body, where=None):
        p = (where or self.bin) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("#!/bin/sh\n" + body)
        p.chmod(0o755)

    def run_checker(self, *args, hide=()):
        path = self.bin.as_posix() + os.pathsep + hidepath.hidden_path(
            str(self.tmp / ("sys%d" % len(list(self.tmp.iterdir())))),
            list(hide) + ["uv", "poetry", "python", "ruff", "mypy", "npm", "node", "go", "golangci-lint"])
        r = subprocess.run(["sh", str(CHECKER)] + list(args), cwd=str(self.tmp),
                           env={"PATH": path, "HOME": str(self.tmp)}, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout, r.stderr

    def runners(self):
        log = self.proj / ".runner-log"
        return log.read_text().split() if log.exists() else []

    def test_system_tools_report_their_versions(self):
        code, out, _ = self.run_checker("poc-harden", "uv", "node", "npm", "go", "golangci-lint")
        self.assertEqual(code, 0, out)
        self.assertIn("ok: uv 0.13.9", out)
        self.assertIn("ok: npm 11.4.0", out)
        self.assertIn("ok: node 24.1.0", out)
        self.assertIn("ok: go 1.27.4", out)
        self.assertIn("ok: golangci-lint 2.15.0", out)

    def test_missing_system_tools(self):
        for tool in ("uv", "node", "npm", "go", "golangci-lint"):
            (self.bin / tool).unlink()
            code, out, _ = self.run_checker("poc-harden", tool)
            self.assertEqual(code, 1, (tool, out))
            self.assertIn("MISSING: %s is needed by /spike-loop:poc-harden" % tool, out)

    def test_uv_is_the_default_runner(self):
        (self.proj / ".has-python-test").write_text("")
        (self.proj / ".has-ruff").write_text("")
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "python-test", "ruff")
        self.assertEqual(code, 0, out)
        self.assertIn("ok: python-test", out)
        self.assertIn("ok: ruff 1.2.3", out)
        self.assertEqual(set(self.runners()), {"uv"})

    def test_poetry_when_only_a_poetry_lock(self):
        (self.proj / "poetry.lock").write_text("")
        (self.proj / ".has-python-test").write_text("")
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "python-test")
        self.assertEqual((code, set(self.runners())), (0, {"poetry"}), out)
        (self.proj / "uv.lock").write_text("")
        (self.proj / ".runner-log").unlink()
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "python-test")
        self.assertEqual((code, set(self.runners())), (0, {"uv"}), out)

    def test_a_venv_with_no_lock_file(self):
        self.fake("python", '[ -f "$PWD/.has-python-test" ]\n', where=self.proj / ".venv" / "bin")
        self.fake("mypy", 'echo "mypy 1.15.0 (compiled: yes)"\n', where=self.proj / ".venv" / "bin")
        (self.proj / ".has-python-test").write_text("")
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "python-test", "mypy")
        self.assertEqual(code, 0, out)
        self.assertIn("ok: mypy 1.15.0", out)
        self.assertEqual(self.runners(), [])

    def test_the_runner_option_wins(self):
        (self.proj / "uv.lock").write_text("")
        (self.proj / ".has-python-test").write_text("")
        code, out, _ = self.run_checker("--dir", str(self.proj), "--runner", "poetry run", "poc-harden", "python-test")
        self.assertEqual((code, set(self.runners())), (0, {"poetry"}), out)

    def test_missing_python_test_tools_name_the_fix(self):
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "python-test", "ruff", "mypy")
        self.assertEqual(code, 1, out)
        line = next(l for l in out.splitlines() if l.startswith("MISSING: pytest"))
        self.assertIn("pytest, pytest-cov and coverage are needed by /spike-loop:poc-harden for the coverage gate", line)
        self.assertIn("`uv add --dev pytest pytest-cov`", line)
        self.assertIn("`uv sync`", line)
        self.assertIn("`uv add --dev ruff`", out)
        self.assertEqual(out.strip().splitlines()[-1], "prereqs: missing python-test ruff mypy")

    def test_node_tools_through_npm_exec(self):
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "prettier", "eslint")
        self.assertEqual(code, 1, out)
        self.assertIn("`npm install --save-dev prettier`", out)
        self.fake("prettier", 'echo 3.5.0\n', where=self.proj / "node_modules" / ".bin")
        self.fake("eslint", 'echo v10.16.0\n', where=self.proj / "node_modules" / ".bin")
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "prettier", "eslint")
        self.assertEqual(code, 0, out)
        self.assertIn("ok: prettier 3.5.0", out)
        self.assertIn("ok: eslint 10.16.0", out)

    def test_tsc_through_npm_exec(self):
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "tsc")
        self.assertEqual(code, 1, out)
        self.assertIn("MISSING: tsc is needed by /spike-loop:poc-harden for the type check", out)
        self.assertIn("`npm install --save-dev typescript@~6.0`", out)
        self.fake("tsc", 'echo "Version 5.9.3"\n', where=self.proj / "node_modules" / ".bin")
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "tsc")
        self.assertEqual(code, 0, out)
        self.assertIn("ok: tsc 5.9.3", out)

    def test_the_chosen_runner_is_printed(self):
        (self.proj / ".has-python-test").write_text("")
        cases = [((), "runner: uv"), ((("poetry.lock", ""),), "runner: poetry run")]
        for files, want in cases:
            for name, text in files:
                (self.proj / name).write_text(text)
            code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "python-test")
            self.assertIn(want, out.splitlines(), out)
        code, out, _ = self.run_checker("--dir", str(self.proj), "--runner", "hatch run", "poc-harden", "python-test")
        self.assertIn("runner: the Runner field", out.splitlines(), out)
        code, out, _ = self.run_checker("--dir", str(self.proj), "poc-harden", "prettier")
        self.assertFalse([l for l in out.splitlines() if l.startswith("runner:")], out)  # not for Node tools
        self.assertEqual(out.strip().splitlines()[-1].split(":")[0], "prereqs")

    def test_project_tools_need_a_directory(self):
        code, out, _ = self.run_checker("poc-harden", "python-test")
        self.assertEqual(code, 2, out)
        code, out, _ = self.run_checker("--dir", str(self.tmp / "nope"), "poc-harden", "git")
        self.assertEqual(code, 2, out)
        self.assertNotIn(str(self.tmp), out)

    def test_output_never_holds_the_project_path(self):
        code, out, err = self.run_checker("--dir", str(self.proj), "poc-harden", "python-test", "ruff", "prettier")
        self.assertNotIn(str(self.tmp), out + err)


class RegistryDocTests(unittest.TestCase):
    def test_doc_matches_the_registry(self):
        script = CHECKER.read_text()
        doc = (ROOT / "docs" / "prerequisites.md").read_text()
        install = dict(re.findall(r"^    ([\w-]+)\) echo '([^']*)' ;;$", script, re.M))
        self.assertEqual(sorted(install), sorted(TOOLS))  # every tool, system and project, has install text
        for tool, text in install.items():
            row = [l for l in doc.splitlines() if l.startswith("| `%s` |" % tool)]
            self.assertEqual(len(row), 1, tool)
            self.assertIn(text, row[0], tool)

    def test_readme_points_at_the_doc(self):
        self.assertIn("docs/prerequisites.md", (ROOT / "README.md").read_text())


if __name__ == "__main__":
    unittest.main()
