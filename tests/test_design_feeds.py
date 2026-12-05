"""Contract tests: the agreed Shape and design reach the build, the code review, harden and the README (#75).
Run: python3 -m unittest discover -s tests
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"


def read(*parts):
    return (PLUGIN.joinpath(*parts)).read_text()


class DesignFeedsTests(unittest.TestCase):
    def test_poc_build_puts_the_agreed_shape_and_design_in_the_brief(self):
        step2 = next(l for l in read("skills", "poc-build", "SKILL.md").splitlines() if l.startswith("2. **Call the agent.**"))
        for text in ("`Shape agreed:` line, put that section in the brief as text",
                     "starts `Design agreed:`", "the build-plan item that matches the task",
                     "Components, Data model, Interfaces and Run setup sections, and Decisions",
                     "report anything the task needs that departs from them",
                     "exists but is not agreed, say so to the user in one line and leave it out of the brief"):
            self.assertIn(text, step2)

    def test_implementer_reports_departures_and_never_edits_the_design(self):
        text = read("agents", "implementer.md")
        self.assertIn("`Departs from the design: <what and why>`", text)
        self.assertIn("Never change the design documents.", text)

    def test_both_reviewers_share_the_agreed_design_item(self):
        lines = [next(l for l in read("agents", a).splitlines() if l.startswith("7. Agreed design:"))
                 for a in ("reviewer.md", "reviewer-lite.md")]
        self.assertEqual(lines[0], lines[1])
        for text in ("one MAJOR finding", "no `pivot` entry", "Skip this item when neither is agreed",
                     "with none named, skip this item"):
            self.assertIn(text, lines[0])

    def test_harden_warns_and_names_the_docs_folder_to_the_reviewers(self):
        text = read("skills", "poc-harden", "SKILL.md")
        self.assertIn("`Warning: the Shape was never agreed`", text)
        self.assertIn("`Warning: the design was never agreed`", text)
        self.assertIn("it is a warning, not a gate", text)
        for agent in ("reviewer-lite", "reviewer"):
            line = next(l for l in text.splitlines() if "`spike-loop:%s` agent" % agent in l)
            self.assertIn("the docs folder", line)

    def test_packager_writes_the_architecture_section_from_the_agreed_design(self):
        text = read("agents", "packager.md")
        self.assertIn("add an `## Architecture` section from it", text)
        self.assertIn("Leave the section out when neither is agreed.", text)
        self.assertIn("Copy no customer or deal names into it", text)


if __name__ == "__main__":
    unittest.main()
