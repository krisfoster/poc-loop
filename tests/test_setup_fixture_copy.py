"""The eval fixture wf-setup-nowf is a copy of wf-spec-base without spec/workflow.yml (#172). It must not drift:
same set of paths (bar that file), same contents, and tools/gh executable in both. Modes are otherwise ignored.
Run: python3 -m unittest discover -s tests
"""
import os
import unittest
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "evals" / "fixtures"
BASE = FIXTURES / "wf-spec-base"
COPY = FIXTURES / "wf-setup-nowf"
REMOVED = "spec/workflow.yml"


def files(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


class SetupFixtureCopyTests(unittest.TestCase):
    def test_same_paths_except_the_workflow_file(self):
        self.assertEqual([f for f in files(BASE) if f != REMOVED], files(COPY))

    def test_base_holds_the_removed_file_and_the_copy_does_not(self):
        self.assertTrue((BASE / REMOVED).is_file())
        self.assertFalse((COPY / REMOVED).exists())

    def test_same_contents(self):
        for rel in files(COPY):
            self.assertEqual((BASE / rel).read_bytes(), (COPY / rel).read_bytes(), "%s differs" % rel)

    def test_fake_gh_is_executable_in_both(self):
        for root in (BASE, COPY):
            self.assertTrue(os.access(str(root / "tools" / "gh"), os.X_OK), "%s/tools/gh is not executable" % root.name)


if __name__ == "__main__":
    unittest.main()
