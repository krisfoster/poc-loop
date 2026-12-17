"""Tests for tools/changelog_check.py on temporary git repos."""

import subprocess
from pathlib import Path

import pytest

from tools import changelog_check

BASE_LOG = "# Changelog\n\n## Unreleased\n\n- **old** (#1). Old.\n\n## 1.0.0\n\n- **first** (#2). First.\n"
PLUGIN = "plugins/spike-loop/.claude-plugin/plugin.json"


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "-C", str(root), *args],
        check=True,
        capture_output=True,
    )


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    write(tmp_path, "CHANGELOG.md", BASE_LOG)
    write(tmp_path, "src/a.py", "x = 1\n")
    write(tmp_path, "docs/a.md", "a\n")
    write(tmp_path, PLUGIN, '{"version": "1.0.0"}\n')
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "checkout", "-q", "-b", "feature")
    return tmp_path


def commit(root: Path, message: str = "change") -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def run(root: Path, *extra: str, capsys: pytest.CaptureFixture[str]) -> "tuple[int, str]":
    code = changelog_check.main(["--root", str(root), *extra])
    return code, capsys.readouterr().out


def entry(root: Path, line: str, heading: str = "## Unreleased") -> None:
    text = BASE_LOG
    if heading == "## Unreleased":
        text = text.replace("## Unreleased\n\n", f"## Unreleased\n\n{line}\n")
    else:
        text = text.replace("## 1.0.0\n\n", f"## 1.0.0\n\n{line}\n")
    write(root, "CHANGELOG.md", text)


def test_entry_in_unreleased_passes(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/a.py", "x = 2\n")
    entry(repo, "- **new** (#126). New.")
    commit(repo)
    assert run(repo, capsys=capsys) == (0, "")


def test_no_entry_fails_naming_changelog(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/a.py", "x = 2\n")
    commit(repo)
    code, out = run(repo, capsys=capsys)
    assert code == 1
    assert "CHANGELOG.md" in out
    assert len(out.splitlines()) == 1


def test_docs_and_spec_only_passes(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "docs/a.md", "b\n")
    write(repo, "spec/x.md", "c\n")
    commit(repo)
    assert run(repo, capsys=capsys)[0] == 0


def test_release_commit_passes(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, PLUGIN, '{"version": "1.1.0"}\n')
    write(repo, "CHANGELOG.md", BASE_LOG.replace("## 1.0.0", "## 1.1.0\n\n## 1.0.0"))
    commit(repo)
    assert run(repo, capsys=capsys)[0] == 0


def test_plugin_json_with_source_change_fails(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, PLUGIN, '{"version": "1.1.0"}\n')
    write(repo, "src/a.py", "x = 3\n")
    commit(repo)
    assert run(repo, capsys=capsys)[0] == 1


def test_none_trailer_passes(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/a.py", "x = 2\n")
    commit(repo, "tidy\n\nChangelog: none")
    assert run(repo, capsys=capsys)[0] == 0


def test_issue_number_must_match(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/a.py", "x = 2\n")
    entry(repo, "- **new** (#127). New.")
    commit(repo)
    code, out = run(repo, "--issue", "126", capsys=capsys)
    assert code == 1
    assert "#126" in out
    assert run(repo, "--issue", "127", capsys=capsys)[0] == 0


def test_issue_126_passes_when_named(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/a.py", "x = 2\n")
    entry(repo, "- **new** (#126). New.")
    commit(repo)
    assert run(repo, "--issue", "126", capsys=capsys)[0] == 0


def test_line_under_released_heading_fails(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/a.py", "x = 2\n")
    entry(repo, "- **late** (#126). Late.", heading="## 1.0.0")
    commit(repo)
    assert run(repo, capsys=capsys)[0] == 1


def test_uncommitted_entry_counts(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/a.py", "x = 2\n")
    entry(repo, "- **new** (#126). New.")
    assert run(repo, capsys=capsys)[0] == 0


def test_unknown_base_fails(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(repo, "--base", "nope", capsys=capsys)
    assert code == 1
    assert "not found" in out
    assert len(out.splitlines()) == 1


def test_origin_base_is_tried(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    git(repo, "update-ref", "refs/remotes/origin/trunk", "main")
    write(repo, "src/a.py", "x = 2\n")
    commit(repo)
    code, _ = run(repo, "--base", "trunk", capsys=capsys)
    assert code == 1  # resolved via origin/trunk, then no entry


def test_unreleased_range_stops_at_next_heading() -> None:
    lines = ["# T", "## Unreleased", "a", "## 1.0.0", "b"]
    section: range | None = changelog_check.unreleased_range(lines)
    assert section == range(3, 4)
    assert changelog_check.unreleased_range(["# T"]) is None
