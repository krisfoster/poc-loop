"""Contract tests for the architecture guides in plugins/spike-loop/architecture/ (#71).
Run: python3 -m unittest discover -s tests
"""
import datetime
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
DIR = PLUGIN / "architecture"
RESEARCH = ROOT / "docs" / "architecture" / "research"
EVIDENCE = "https://github.com/krisfoster/poc-loop/blob/main/docs/architecture/research/"
sys.path.insert(0, str(ROOT / "evals"))

# guide -> (research document it is distilled from, table header, minimum rows)
GUIDES = {
    "python": ("python.md", "| Job | Default | Alternatives (when) | Avoid |", 10),
    "node": ("node.md", "| Job | Default | Alternatives (when) | Avoid |", 10),
    "go": ("go.md", "| Job | Default | Alternatives (when) | Avoid |", 10),
    "datastores": ("databases.md", "| Workload | Default | Alternatives (when) | Avoid |", 8),
    "running": ("architecture.md", "| Topic | Default | Move on when | To what |", 8),
}
MAX_LINES = 80


def read(name):
    return (DIR / ("%s.md" % name)).read_text()


def section(text, heading):
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return m.group(1) if m else None


class GuideTests(unittest.TestCase):
    def test_the_guides_are_exactly_the_expected_set(self):
        # docs-guide is the docs agent's rules file, not a choices table (#127).
        self.assertEqual({p.stem for p in DIR.glob("*.md")}, set(GUIDES) | {"docs-guide"})

    def test_every_constitution_language_has_a_guide(self):
        langs = {p.stem for p in (PLUGIN / "constitutions").glob("*.md")} - {"base"}
        self.assertTrue(langs)
        self.assertLessEqual(langs, set(GUIDES))

    def test_checked_date(self):
        for name in GUIDES:
            with self.subTest(name):
                m = re.search(r"^Checked: (\d{4}-\d{2}-\d{2})$", read(name), re.M)
                self.assertIsNotNone(m)
                day = datetime.date.fromisoformat(m.group(1))
                self.assertLessEqual(day, datetime.date.today())

    def test_evidence_links_to_the_research_in_the_repo(self):
        for name, (doc, _, _) in GUIDES.items():
            with self.subTest(name):
                self.assertIn("Evidence: %s%s\n" % (EVIDENCE, doc), read(name))
                self.assertTrue((RESEARCH / doc).is_file(), doc)

    def test_choices_table(self):
        for name, (_, header, min_rows) in GUIDES.items():
            with self.subTest(name):
                body = section(read(name), "Choices")
                self.assertIsNotNone(body)
                lines = [l for l in body.splitlines() if l.startswith("|")]
                self.assertEqual(lines[0], header)
                self.assertEqual(lines[1], "|---|---|---|---|")
                rows = lines[2:]
                self.assertGreaterEqual(len(rows), min_rows)
                for row in rows:
                    cells = [c.strip() for c in row.strip("|").split(" | ")]
                    self.assertEqual(len(cells), 4, row)
                    self.assertTrue(all(cells), row)

    def test_says_how_to_use_it(self):
        for name in GUIDES:
            with self.subTest(name):
                t = read(name)
                self.assertIn("How to use it:", t)
                self.assertIn("/spike-loop:poc-research", t)
                self.assertIn("more than 6 months old", t)

    def test_one_page_and_house_style(self):
        for name in GUIDES:
            with self.subTest(name):
                t = read(name)
                self.assertLessEqual(len(t.splitlines()), MAX_LINES)
                self.assertNotIn(chr(0x2014), t)  # no em dashes

    def test_eval_plugin_copy_includes_the_guides(self):
        from harness import runner
        self.assertIn("architecture", runner.PLUGIN_DIRS)


if __name__ == "__main__":
    unittest.main()
