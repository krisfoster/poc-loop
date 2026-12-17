"""Fail a branch that changes the repo without adding an entry to CHANGELOG.md.

Diffs the working tree against the merge-base of HEAD and `--base` (default
`main`, then `origin/<base>`). Exit 0 when the branch is exempt or adds a line
inside the `## Unreleased` section; exit 1 with one line otherwise. Stdlib only,
no network.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

CHANGELOG = "CHANGELOG.md"
PLUGIN_JSON = "plugins/spike-loop/.claude-plugin/plugin.json"
EXEMPT_DIRS = ("docs/", "spec/")
TRAILER = re.compile(r"^Changelog:[ \t]*none[ \t]*$", re.IGNORECASE | re.MULTILINE)
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)


def resolve_base(root: Path, base: str) -> str | None:
    """Return the newer merge-base of HEAD with `base` and `origin/<base>`."""
    found: list[str] = []
    for ref in (base, f"origin/{base}"):
        if git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode != 0:
            continue
        merged = git(root, "merge-base", "HEAD", ref)
        if merged.returncode == 0 and merged.stdout.strip():
            found.append(merged.stdout.strip())
    # Prefer the descendant, so a stale local base cannot hide a missing entry.
    if len(found) == 2 and git(root, "merge-base", "--is-ancestor", found[0], found[1]).returncode == 0:
        return found[1]
    return found[0] if found else None


def changed_files(root: Path, merge_base: str) -> list[str]:
    tracked = git(root, "diff", "--name-only", "--no-renames", merge_base).stdout.splitlines()
    untracked = git(root, "ls-files", "--others", "--exclude-standard").stdout.splitlines()
    return sorted(set(tracked) | set(untracked))


def is_exempt_path(path: str) -> bool:
    return path == CHANGELOG or path.startswith(EXEMPT_DIRS)


def unreleased_range(lines: Sequence[str]) -> range | None:
    """1-based line numbers strictly between `## Unreleased` and the next `## `."""
    start: int | None = None
    for number, line in enumerate(lines, start=1):
        if start is None:
            if re.match(r"^##[ \t]+Unreleased\b", line):
                start = number + 1
        elif re.match(r"^##[ \t]", line):
            return range(start, number)
    return None if start is None else range(start, len(lines) + 1)


def added_unreleased_lines(root: Path, merge_base: str) -> list[str]:
    """Lines added to CHANGELOG.md (working tree vs merge-base) inside Unreleased."""
    path = root / CHANGELOG
    if not path.is_file():
        return []
    section = unreleased_range(path.read_text(encoding="utf-8").splitlines())
    if section is None:
        return []
    if git(root, "ls-files", "--error-unmatch", "--", CHANGELOG).returncode == 0:
        diff = git(root, "diff", "-U0", merge_base, "--", CHANGELOG).stdout
    else:
        # Untracked: every line is added. --no-index leaves the index alone.
        diff = git(root, "diff", "--no-index", "-U0", "--", "/dev/null", CHANGELOG).stdout
    added: list[str] = []
    new_line = 0
    for row in diff.splitlines():
        hunk = HUNK.match(row)
        if hunk:
            new_line = int(hunk.group(1))
        elif row.startswith("+") and not row.startswith("+++"):
            if new_line in section:
                added.append(row[1:])
            new_line += 1
    return [line for line in added if line.strip()]


def check(root: Path, base: str, issue: int | None) -> str | None:
    """Return None when satisfied or exempt, else the one-line failure."""
    merge_base = resolve_base(root, base)
    if merge_base is None:
        return f"base {base} not found (tried {base} and origin/{base})"
    files = changed_files(root, merge_base)
    if all(is_exempt_path(f) for f in files):
        return None
    if set(files) <= {CHANGELOG, PLUGIN_JSON}:
        return None
    messages = git(root, "log", "--format=%B", f"{merge_base}..HEAD").stdout
    if TRAILER.search(messages):
        return None
    added = added_unreleased_lines(root, merge_base)
    if not added:
        return f"{CHANGELOG} has no added line under '## Unreleased'; add an entry or a 'Changelog: none' trailer"
    if issue is not None and not any(re.search(rf"#{issue}\b", line) for line in added):
        return f"{CHANGELOG} has no added line under '## Unreleased' naming #{issue}"
    return None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="main")
    parser.add_argument("--issue", type=int)
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    top = git(Path(args.root), "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        print("not a git repository")
        return 1
    problem = check(Path(top.stdout.strip()), args.base, args.issue)
    if problem is None:
        return 0
    print(problem)
    return 1


if __name__ == "__main__":
    sys.exit(main())
