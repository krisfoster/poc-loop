"""The newest plugin version named by a committed eval baseline must equal plugin.json's version.

Run `python3 evals/run_eval.py baseline` to make a baseline for the shipping version.
"""

import json
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
BASELINES = ROOT / "evals" / "baselines"
PLUGIN_JSON = ROOT / "plugins" / "spike-loop" / ".claude-plugin" / "plugin.json"

REFRESH_HINT = "run `python3 evals/run_eval.py baseline` (see evals/README.md)"


def parse_version(text: object, where: str) -> Tuple[int, ...]:
    """Return a version such as `0.10.0` as a tuple of integers.

    Raise AssertionError for an empty or non-numeric entry.
    """
    parts = text.strip().split(".") if isinstance(text, str) else []
    if not parts or not all(p.isascii() and p.isdigit() for p in parts):
        raise AssertionError(f"{where}: plugin_versions entry {text!r} is not a numeric version")
    numbers = [int(p) for p in parts]
    while len(numbers) < 3:  # "1.0" equals "1.0.0"
        numbers.append(0)
    return tuple(numbers)


def baseline_versions(baselines_dir: Path) -> List[Tuple[int, ...]]:
    """Return every version named in a `plugin_versions` list under the directory.

    A file with no `plugin_versions` list (such as costs.json) is skipped.
    """
    found: List[Tuple[int, ...]] = []
    for path in sorted(baselines_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        versions = data.get("plugin_versions") if isinstance(data, dict) else None
        if not isinstance(versions, list):
            continue
        for entry in versions:
            found.append(parse_version(entry, path.name))
    return found


def check_baseline(baselines_dir: Path, plugin_version: Optional[str]) -> None:
    """Raise AssertionError unless the newest baseline version equals the plugin version."""
    if not plugin_version:
        raise AssertionError("plugin.json has no version")
    plugin = parse_version(plugin_version, "plugin.json")
    found = baseline_versions(baselines_dir)
    if not found:
        raise AssertionError(f"no baseline under {baselines_dir.name}/ names a version; {REFRESH_HINT}")
    newest = max(found)
    if newest != plugin:
        newest_text = ".".join(str(n) for n in newest)
        raise AssertionError(
            f"newest eval baseline is {newest_text} but plugin.json is {plugin_version}; {REFRESH_HINT}"
        )


class BaselineVersionTests(unittest.TestCase):
    def _dir(self, files: dict) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, content in files.items():
            (Path(tmp.name) / name).write_text(json.dumps(content), encoding="utf-8")
        return Path(tmp.name)

    def test_equal_passes(self) -> None:
        check_baseline(self._dir({"1.0.0-workflow.json": {"plugin_versions": ["1.0.0"]}}), "1.0.0")

    def test_older_fails(self) -> None:
        d = self._dir({"0.6.0-workflow.json": {"plugin_versions": ["0.6.0"]}})
        with self.assertRaisesRegex(AssertionError, "baseline"):
            check_baseline(d, "1.0.0")

    def test_newer_fails(self) -> None:
        d = self._dir({"2.0.0-workflow.json": {"plugin_versions": ["2.0.0"]}})
        with self.assertRaises(AssertionError):
            check_baseline(d, "1.0.0")

    def test_newest_across_files_is_used(self) -> None:
        d = self._dir(
            {
                "0.6.0-workflow.json": {"plugin_versions": ["0.6.0"]},
                "1.0.0-workflow.json": {"plugin_versions": ["1.0.0"]},
            }
        )
        check_baseline(d, "1.0.0")

    def test_integer_compare_not_string(self) -> None:
        d = self._dir(
            {
                "a.json": {"plugin_versions": ["0.9.0"]},
                "b.json": {"plugin_versions": ["0.10.0"]},
            }
        )
        check_baseline(d, "0.10.0")
        with self.assertRaises(AssertionError):
            check_baseline(d, "0.9.0")

    def test_none_with_plugin_versions_fails(self) -> None:
        d = self._dir({"other.json": {"cases": {}}})
        with self.assertRaisesRegex(AssertionError, "names a version"):
            check_baseline(d, "1.0.0")

    def test_costs_json_is_skipped(self) -> None:
        d = self._dir(
            {
                "costs.json": {"_note": "x", "poc-log/basic": 0.1},
                "1.0.0-workflow.json": {"plugin_versions": ["1.0.0"]},
            }
        )
        check_baseline(d, "1.0.0")

    def test_empty_entry_fails(self) -> None:
        d = self._dir({"a.json": {"plugin_versions": [""]}})
        with self.assertRaisesRegex(AssertionError, "not a numeric version"):
            check_baseline(d, "1.0.0")

    def test_non_numeric_entry_fails(self) -> None:
        d = self._dir({"a.json": {"plugin_versions": ["1.0.0-rc1"]}})
        with self.assertRaisesRegex(AssertionError, "not a numeric version"):
            check_baseline(d, "1.0.0")

    def test_short_version_equals_padded(self) -> None:
        check_baseline(self._dir({"a.json": {"plugin_versions": ["1.0"]}}), "1.0.0")

    def test_missing_plugin_version_fails(self) -> None:
        d = self._dir({"a.json": {"plugin_versions": ["1.0.0"]}})
        with self.assertRaises(AssertionError):
            check_baseline(d, None)

    def test_real_tree_agrees(self) -> None:
        version = json.loads(PLUGIN_JSON.read_text(encoding="utf-8")).get("version")
        check_baseline(BASELINES, version)


if __name__ == "__main__":
    unittest.main()
