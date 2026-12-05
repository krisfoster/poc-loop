"""Tests for scripts/guide_age.py, the architecture guides' staleness check (#76).
Run: python3 -m unittest discover -s tests
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
SCRIPT = PLUGIN / "scripts" / "guide_age.py"


def run(*args):
    p = subprocess.run([sys.executable, str(SCRIPT)] + list(args), capture_output=True, text=True)
    return p.returncode, p.stdout


class GuideAgeTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.d), True)

    def guide(self, name, checked):
        (self.d / ("%s.md" % name)).write_text("# Guide\n\nChecked: %s\nEvidence: x\n" % checked)

    def test_fresh_within_six_months(self):
        self.guide("python", "2026-12-04")
        self.guide("go", "2026-11-01")
        code, out = run("--dir", str(self.d), "--today", "2027-04-01")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["guides: oldest checked 2026-11-01 (go), 151 days ago", "guides: fresh"])

    def test_stale_after_six_months_uses_the_oldest(self):
        self.guide("python", "2026-12-04")
        self.guide("running", "2026-05-01")
        code, out = run("--dir", str(self.d), "--today", "2026-12-05")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[1], "guides: stale")
        self.assertIn("(running), 218 days ago", out)

    def test_boundary_is_183_days(self):
        self.guide("python", "2026-01-01")
        self.assertIn("guides: fresh", run("--dir", str(self.d), "--today", "2026-07-03")[1])  # 183 days
        self.assertIn("guides: stale", run("--dir", str(self.d), "--today", "2026-07-04")[1])  # 184 days
        self.assertIn("guides: stale", run("--dir", str(self.d), "--today", "2026-02-01", "--max-days", "30")[1])

    def test_problems_exit_3_with_one_line(self):
        cases = []
        cases.append(("no architecture folder", ["--dir", str(self.d / "missing")]))
        cases.append(("no guides", ["--dir", str(self.d)]))
        for reason, args in cases:
            code, out = run(*(args + ["--today", "2026-12-05"]))
            self.assertEqual((code, out.strip()), (3, "guides: could not check (%s)" % reason))
        (self.d / "python.md").write_text("# Guide\n\nno date\n")
        self.assertEqual(run("--dir", str(self.d))[1].strip(), "guides: could not check (python.md has no Checked: date)")
        self.guide("python", "2027-01-01")
        code, out = run("--dir", str(self.d), "--today", "2026-12-05")
        self.assertEqual(code, 3)
        self.assertIn("in the future", out)

    def test_the_shipped_guides_are_read(self):
        code, out = run()
        self.assertEqual(code, 0, out)
        self.assertRegex(out.splitlines()[0], r"^guides: oldest checked \d{4}-\d{2}-\d{2} \(\w+\), \d+ days ago$")

    def test_skills_run_it_and_warn(self):
        for skill in ("poc-help", "poc-start", "poc-design"):
            text = (PLUGIN / "skills" / skill / "SKILL.md").read_text()
            with self.subTest(skill):
                front = text.split("---", 2)[1]
                allowed = front.split("allowed-tools:", 1)[1].split("\ndisallowed-tools:")[0]
                # In allowed-tools, never in disallowed-tools (a poc-help draft put it there and the call was refused).
                self.assertIn('Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py" *)', allowed)
                self.assertNotIn("guide_age", front.split("\ndisallowed-tools:", 1)[1] if "\ndisallowed-tools:" in front else "")
                self.assertIn('python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py"', text.split("---", 2)[2])
                self.assertIn("guides: stale", text)


if __name__ == "__main__":
    unittest.main()
