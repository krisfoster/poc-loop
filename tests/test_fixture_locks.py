"""The eval fixtures' lock files hold no package version with a known advisory (issue #30).
Run: python3 -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Package: the first version with the fix, and the advisory. Add a row when Dependabot reports one.
FIXED_IN = {
    "pytest": ((9, 0, 3), "GHSA-6w46-j5rx-g56g, vulnerable tmpdir handling"),
}


def version(text):
    return tuple(int(p) for p in re.findall(r"\d+", text)[:3])


def locked(lock):
    """Every (name, version) in a uv.lock, from [[package]] entries and dependency pins."""
    text = lock.read_text()
    found = set(re.findall(r'^\[\[package\]\]\nname = "([^"]+)"\nversion = "([^"]+)"', text, re.M))
    found |= set(re.findall(r'\{ name = "([^"]+)", version = "([^"]+)"', text))
    return found


class FixtureLockTests(unittest.TestCase):
    def test_locks_are_found(self):
        self.assertTrue(list((ROOT / "evals" / "fixtures").glob("*/uv.lock")))

    def test_no_locked_version_has_a_known_advisory(self):
        for lock in (ROOT / "evals" / "fixtures").glob("*/uv.lock"):
            for name, ver in locked(lock):
                if name in FIXED_IN:
                    fixed, advisory = FIXED_IN[name]
                    self.assertGreaterEqual(version(ver), fixed,
                                            "%s: %s %s (%s)" % (lock.relative_to(ROOT), name, ver, advisory))

    def test_fixture_projects_require_a_python_the_fixes_support(self):
        # pytest 9 needs Python 3.10, so a fixture that still allows 3.9 locks a vulnerable pytest for it.
        for lock in (ROOT / "evals" / "fixtures").glob("*/uv.lock"):
            project = lock.parent / "pyproject.toml"
            m = re.search(r'^requires-python = ">=(\d+)\.(\d+)"', project.read_text(), re.M)
            if m:
                self.assertGreaterEqual((int(m.group(1)), int(m.group(2))), (3, 10), project.relative_to(ROOT))


if __name__ == "__main__":
    unittest.main()
