"""Tests for tools/changelog_check.py on temporary git repos."""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import changelog_check  # noqa: E402

BASE_LOG = "# Changelog\n\n## Unreleased\n\n- **old** (#1). Old.\n\n## 1.0.0\n\n- **first** (#2). First.\n"
PLUGIN = "plugins/spike-loop/.claude-plugin/plugin.json"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def commit(root: Path, message: str = "change") -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def entry(root: Path, line: str, heading: str = "## Unreleased") -> None:
    if heading == "## Unreleased":
        text = BASE_LOG.replace("## Unreleased\n\n", f"## Unreleased\n\n{line}\n")
    else:
        text = BASE_LOG.replace("## 1.0.0\n\n", f"## 1.0.0\n\n{line}\n")
    write(root, "CHANGELOG.md", text)


class ChangelogCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        write(self.repo, "CHANGELOG.md", BASE_LOG)
        write(self.repo, "src/a.py", "x = 1\n")
        write(self.repo, "docs/a.md", "a\n")
        write(self.repo, PLUGIN, '{"version": "1.0.0"}\n')
        commit(self.repo, "base")
        git(self.repo, "checkout", "-q", "-b", "feature")

    def run_check(self, *extra: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = changelog_check.main(["--root", str(self.repo), *extra])
        return code, buf.getvalue()

    def test_entry_in_unreleased_passes(self) -> None:
        write(self.repo, "src/a.py", "x = 2\n")
        entry(self.repo, "- **new** (#126). New.")
        commit(self.repo)
        self.assertEqual(self.run_check(), (0, ""))

    def test_no_entry_fails_naming_changelog(self) -> None:
        write(self.repo, "src/a.py", "x = 2\n")
        commit(self.repo)
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("CHANGELOG.md", out)
        self.assertEqual(len(out.splitlines()), 1)

    def test_docs_and_spec_only_passes(self) -> None:
        write(self.repo, "docs/a.md", "b\n")
        write(self.repo, "spec/x.md", "c\n")
        commit(self.repo)
        self.assertEqual(self.run_check()[0], 0)

    def test_move_into_docs_is_not_exempt(self) -> None:
        git(self.repo, "mv", "src/a.py", "docs/a.py")
        commit(self.repo)
        self.assertEqual(self.run_check()[0], 1)

    def test_release_commit_passes(self) -> None:
        write(self.repo, PLUGIN, '{"version": "1.1.0"}\n')
        write(self.repo, "CHANGELOG.md", BASE_LOG.replace("## 1.0.0", "## 1.1.0\n\n## 1.0.0"))
        commit(self.repo)
        self.assertEqual(self.run_check()[0], 0)

    def test_plugin_json_with_source_change_fails(self) -> None:
        write(self.repo, PLUGIN, '{"version": "1.1.0"}\n')
        write(self.repo, "src/a.py", "x = 3\n")
        commit(self.repo)
        self.assertEqual(self.run_check()[0], 1)

    def test_none_trailer_passes(self) -> None:
        write(self.repo, "src/a.py", "x = 2\n")
        commit(self.repo, "tidy\n\nChangelog: none")
        self.assertEqual(self.run_check()[0], 0)

    def test_issue_number_must_match(self) -> None:
        write(self.repo, "src/a.py", "x = 2\n")
        entry(self.repo, "- **new** (#127). New.")
        commit(self.repo)
        code, out = self.run_check("--issue", "126")
        self.assertEqual(code, 1)
        self.assertIn("#126", out)
        self.assertEqual(self.run_check("--issue", "127")[0], 0)

    def test_issue_126_passes_when_named(self) -> None:
        write(self.repo, "src/a.py", "x = 2\n")
        entry(self.repo, "- **new** (#126). New.")
        commit(self.repo)
        self.assertEqual(self.run_check("--issue", "126")[0], 0)

    def test_line_under_released_heading_fails(self) -> None:
        write(self.repo, "src/a.py", "x = 2\n")
        entry(self.repo, "- **late** (#126). Late.", heading="## 1.0.0")
        commit(self.repo)
        self.assertEqual(self.run_check()[0], 1)

    def test_uncommitted_entry_counts(self) -> None:
        write(self.repo, "src/a.py", "x = 2\n")
        entry(self.repo, "- **new** (#126). New.")
        self.assertEqual(self.run_check()[0], 0)

    def test_untracked_changelog_counts_and_index_untouched(self) -> None:
        git(self.repo, "rm", "-q", "--cached", "CHANGELOG.md")
        git(self.repo, "commit", "-q", "-m", "untrack")
        write(self.repo, "src/a.py", "x = 2\n")
        entry(self.repo, "- **new** (#126). New.")
        self.assertEqual(self.run_check("--issue", "126")[0], 0)
        status = git(self.repo, "status", "--porcelain", "CHANGELOG.md")
        self.assertTrue(status.startswith("??"), status)

    def test_unknown_base_fails(self) -> None:
        code, out = self.run_check("--base", "nope")
        self.assertEqual(code, 1)
        self.assertIn("not found", out)
        self.assertEqual(len(out.splitlines()), 1)

    def test_origin_base_is_tried(self) -> None:
        git(self.repo, "update-ref", "refs/remotes/origin/trunk", "main")
        write(self.repo, "src/a.py", "x = 2\n")
        commit(self.repo)
        code, _ = self.run_check("--base", "trunk")
        self.assertEqual(code, 1)  # resolved via origin/trunk, then no entry

    def test_newer_origin_base_wins_over_stale_local(self) -> None:
        git(self.repo, "checkout", "-q", "main")
        write(self.repo, "src/b.py", "y = 1\n")
        commit(self.repo, "advance")
        advanced = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "update-ref", "refs/remotes/origin/main", advanced)
        git(self.repo, "reset", "-q", "--hard", "HEAD~1")  # local main is now stale
        git(self.repo, "checkout", "-q", "-B", "feature", "origin/main")
        self.assertEqual(changelog_check.resolve_base(self.repo, "main"), advanced)

    def test_unreleased_range_stops_at_next_heading(self) -> None:
        lines = ["# T", "## Unreleased", "a", "## 1.0.0", "b"]
        self.assertEqual(changelog_check.unreleased_range(lines), range(3, 4))
        self.assertIsNone(changelog_check.unreleased_range(["# T"]))


if __name__ == "__main__":
    unittest.main()
