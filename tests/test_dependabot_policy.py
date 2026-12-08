"""Checks .github/dependabot.yml against the repo's Dependabot policy (#128).

The file is read line by line with the standard library only (no YAML
library). Only a fixture directory holding a requirements.txt is treated as a
fixture to exclude. evals/fixtures/harden-py-base and
evals/fixtures/wf-core-impl each hold a uv.lock instead: they are known, and
out of reach of the root uv entry, which does not recurse into them.
"""

from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / ".github" / "dependabot.yml"
FIXTURES = ROOT / "evals" / "fixtures"


@dataclass
class Ignore:
    name: str
    update_types: list[str] = field(default_factory=list)


@dataclass
class Entry:
    ecosystem: str
    directory: str = ""
    interval: str = ""
    limit: str = ""
    labels: list[str] = field(default_factory=list)
    ignores: list[Ignore] = field(default_factory=list)


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _inline_list(value: str) -> list[str]:
    value = value.strip()
    if not (value.startswith("[") and value.endswith("]")):
        raise ValueError(f"expected an inline list, got {value!r}")
    return [_unquote(p) for p in value[1:-1].split(",") if p.strip()]


def parse_config(text: str) -> list[Entry]:
    """Parse the `updates:` entries of a dependabot.yml, line by line."""
    entries: list[Entry] = []
    block: str | None = None  # the key whose block list is being read
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- package-ecosystem:"):
            entries.append(Entry(_unquote(line.split(":", 1)[1])))
            block = None
            continue
        if not entries:
            continue
        entry = entries[-1]
        if line.startswith("- dependency-name:"):
            entry.ignores.append(Ignore(_unquote(line.split(":", 1)[1])))
            block = None
        elif line.startswith("- "):
            item = _unquote(line[2:])
            if block == "labels":
                entry.labels.append(item)
            elif block == "update-types":
                if not entry.ignores:
                    raise ValueError("update-types before any dependency-name")
                entry.ignores[-1].update_types.append(item)
        elif ":" in line:
            key, value = (p.strip() for p in line.split(":", 1))
            block = key if key in ("labels", "update-types") and not value else None
            if key == "directory":
                entry.directory = _unquote(value)
            elif key == "interval":
                entry.interval = _unquote(value)
            elif key == "open-pull-requests-limit":
                entry.limit = value
            elif key == "update-types" and value:
                if not entry.ignores:
                    raise ValueError("update-types before any dependency-name")
                entry.ignores[-1].update_types.extend(_inline_list(value))
    return entries


def check_policy(entries: list[Entry], fixture_dirs: list[str]) -> list[str]:
    """Return the policy violations (empty when the policy holds)."""
    problems: list[str] = []
    uv = [e for e in entries if e.ecosystem == "uv" and e.directory == "/"]
    if not uv:
        problems.append('no uv entry with directory "/"')
    for e in uv:
        if e.interval != "weekly":
            problems.append(f"uv interval is {e.interval!r}, not weekly")
        if not e.limit:
            problems.append("uv entry has no open-pull-requests-limit")
        for label in ("dependencies", "priority:low"):
            if label not in e.labels:
                problems.append(f"uv entry lacks label {label}")
        if not any("version-update:semver-major" in i.update_types for i in e.ignores):
            problems.append("uv entry does not ignore version-update:semver-major")
    for directory in fixture_dirs:
        pip = [e for e in entries if e.ecosystem == "pip" and e.directory == directory]
        if not any(i.name == "*" for e in pip for i in e.ignores):
            problems.append(f'no pip entry for {directory} ignoring dependency-name "*"')
    return problems


def fixture_directories() -> list[str]:
    return sorted(f"/evals/fixtures/{p.parent.name}" for p in FIXTURES.glob("*/requirements.txt"))


GOOD = """\
version: 2
updates:
  - package-ecosystem: "uv"
    directory: "/"
    schedule:
      interval: "weekly"
    open-pull-requests-limit: 5
    labels:
      - "dependencies"
      - "priority:low"
    groups:
      all:
        patterns:
          - "*"
    ignore:
      - dependency-name: "*"
        update-types: ["version-update:semver-major"]
  # a comment
  - package-ecosystem: "pip"
    directory: "/evals/fixtures/a"
    schedule:
      interval: "weekly"
    ignore:
      - dependency-name: "*"
"""


class TestRealConfig(unittest.TestCase):
    def test_policy_holds(self) -> None:
        fixtures = fixture_directories()
        self.assertTrue(fixtures, "expected at least one fixture with requirements.txt")
        entries = parse_config(CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(check_policy(entries, fixtures), [])

    def test_no_github_actions_entry(self) -> None:
        entries = parse_config(CONFIG.read_text(encoding="utf-8"))
        self.assertNotIn("github-actions", [e.ecosystem for e in entries])


class TestParser(unittest.TestCase):
    def test_good_sample_passes(self) -> None:
        self.assertEqual(check_policy(parse_config(GOOD), ["/evals/fixtures/a"]), [])

    def test_block_update_types(self) -> None:
        sample = GOOD.replace(
            '        update-types: ["version-update:semver-major"]',
            '        update-types:\n          - "version-update:semver-major"',
        )
        self.assertEqual(check_policy(parse_config(sample), ["/evals/fixtures/a"]), [])

    def test_missing_fixture_entry_fails(self) -> None:
        problems = check_policy(parse_config(GOOD), ["/evals/fixtures/a", "/evals/fixtures/b"])
        self.assertEqual(len(problems), 1)
        self.assertIn("/evals/fixtures/b", problems[0])

    def test_fixture_entry_without_wildcard_ignore_fails(self) -> None:
        sample = GOOD[: GOOD.rindex("    ignore:")]
        self.assertTrue(check_policy(parse_config(sample), ["/evals/fixtures/a"]))

    def test_missing_uv_entry_fails(self) -> None:
        sample = GOOD.replace('"uv"', '"pip"')
        self.assertIn('no uv entry with directory "/"', check_policy(parse_config(sample), []))

    def test_wrong_interval_fails(self) -> None:
        sample = GOOD.replace('interval: "weekly"', 'interval: "daily"', 1)
        self.assertTrue(any("weekly" in p for p in check_policy(parse_config(sample), [])))

    def test_missing_limit_fails(self) -> None:
        sample = GOOD.replace("    open-pull-requests-limit: 5\n", "")
        self.assertTrue(any("limit" in p for p in check_policy(parse_config(sample), [])))

    def test_missing_label_fails(self) -> None:
        sample = GOOD.replace('      - "priority:low"\n', "")
        self.assertTrue(any("priority:low" in p for p in check_policy(parse_config(sample), [])))

    def test_missing_major_ignore_fails(self) -> None:
        sample = GOOD.replace(
            '        update-types: ["version-update:semver-major"]\n',
            '        update-types: ["version-update:semver-minor"]\n',
        )
        self.assertTrue(any("semver-major" in p for p in check_policy(parse_config(sample), [])))

    def test_inline_list_error(self) -> None:
        sample = GOOD.replace('["version-update:semver-major"]', "version-update:semver-major")
        with self.assertRaises(ValueError):
            parse_config(sample)

    def test_update_types_without_ignore_error(self) -> None:
        sample = '  - package-ecosystem: "uv"\n    update-types: ["x"]\n'
        with self.assertRaises(ValueError):
            parse_config(sample)

    def test_empty_text_has_no_entries(self) -> None:
        self.assertEqual(parse_config(""), [])


if __name__ == "__main__":
    unittest.main()
