"""The newest versioned CHANGELOG.md heading must equal plugin.json's version."""

import json
import re
import unittest
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
PLUGIN_JSON = ROOT / "plugins" / "spike-loop" / ".claude-plugin" / "plugin.json"

HEADING = re.compile(r"^## (\d+\.\d+\.\d+)\b", re.MULTILINE)


def check_versions(changelog_text: str, plugin_version: Optional[str]) -> None:
    """Raise AssertionError unless the newest versioned heading equals the version.

    The `## Unreleased` heading is ignored.
    """
    if not plugin_version:
        raise AssertionError("plugin.json has no version")
    match = HEADING.search(changelog_text)
    if match is None:
        raise AssertionError("CHANGELOG.md has no versioned heading")
    if match.group(1) != plugin_version:
        raise AssertionError(
            f"CHANGELOG.md newest version {match.group(1)} differs from "
            f"plugin.json version {plugin_version}"
        )


class ChangelogVersionTests(unittest.TestCase):
    def test_match_passes(self) -> None:
        check_versions("# Changelog\n\n## Unreleased\n\n## 0.6.0\n\n## 0.5.0\n", "0.6.0")

    def test_mismatch_fails(self) -> None:
        with self.assertRaises(AssertionError):
            check_versions("# Changelog\n\n## 0.5.0\n", "0.6.0")

    def test_no_versioned_heading_fails(self) -> None:
        with self.assertRaises(AssertionError):
            check_versions("# Changelog\n\n## Unreleased\n", "0.6.0")

    def test_missing_version_fails(self) -> None:
        with self.assertRaises(AssertionError):
            check_versions("# Changelog\n\n## 0.6.0\n", None)

    def test_real_files_agree(self) -> None:
        version = json.loads(PLUGIN_JSON.read_text(encoding="utf-8")).get("version")
        check_versions(CHANGELOG.read_text(encoding="utf-8"), version)


if __name__ == "__main__":
    unittest.main()
