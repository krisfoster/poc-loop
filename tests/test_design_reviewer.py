"""Contract tests for the design reviewer agent (#72).
Run: python3 -m unittest discover -s tests
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
AGENT = PLUGIN / "agents" / "design-reviewer.md"
CASES = ROOT / "evals" / "cases" / "design-review"


def parts():
    text = AGENT.read_text()
    lines = text.splitlines()
    end = lines.index("---", 1)
    front = {}
    for l in lines[1:end]:
        if ":" in l and not l.startswith(" "):
            k, v = l.split(":", 1)
            front[k.strip()] = v.strip()
    return front, "\n".join(lines[end + 1:])


class DesignReviewerTests(unittest.TestCase):
    def test_read_only(self):
        front, _ = parts()
        tools = {t.strip() for t in front["tools"].split(",")}
        self.assertFalse(tools & {"Edit", "Write", "NotebookEdit", "Agent"}, tools)
        self.assertEqual({t.strip() for t in front["disallowedTools"].split(",")}, {"Edit", "Write", "NotebookEdit"})
        self.assertNotIn("mcp__", front["tools"])

    def test_model_and_budget(self):
        front, body = parts()
        self.assertEqual(front["model"], "sonnet")  # tier 2 callers pass model: opus to the Agent tool
        self.assertEqual(front["maxTurns"], "15")
        self.assertIn("at most 15 tool calls", body)

    def test_is_a_separate_agent_registered_in_the_manifest(self):
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
        self.assertIn("./agents/design-reviewer.md", manifest["agents"])
        # The code reviewer checks code against an agreed design (#75) but does not carry the design-review rubric.
        code_rubric = (PLUGIN / "agents" / "reviewer.md").read_text().split("## Rubric")[1].split("\n## ")[0]
        for item in ("Simplest that works.", "Avoid lists and licences.", "Reasons and risks."):
            self.assertNotIn(item, code_rubric)

    def test_reads_the_guides_from_the_plugin(self):
        _, body = parts()
        for guide in ("running.md", "datastores.md"):
            self.assertIn("${CLAUDE_PLUGIN_ROOT}/architecture/%s" % guide, body)
            self.assertTrue((PLUGIN / "architecture" / guide).is_file())
        for lang in ("python.md", "node.md", "go.md"):
            self.assertIn("`%s`" % lang, body)
            self.assertTrue((PLUGIN / "architecture" / lang).is_file())

    def test_reads_a_draft_or_the_files(self):
        _, body = parts()
        self.assertIn("If your brief contains a draft", body)
        self.assertIn("`## Shape` section of `<docs>/POC.md`", body)
        self.assertIn("`<docs>/DESIGN.md`", body)
        self.assertIn("Never open `.env`", body)

    def test_rubric_has_the_six_items_in_order(self):
        _, body = parts()
        rubric = body.split("## Rubric, in priority order")[1].split("\n## ")[0]
        items = re.findall(r"(?m)^(\d)\. \*\*([^*]+)\*\*", rubric)
        self.assertEqual([n for n, _ in items], ["1", "2", "3", "4", "5", "6"])
        self.assertEqual([t for _, t in items], ["Answers the question.", "Simplest that works.", "Avoid lists and licences.",
                                                 "The customer's stack.", "Gaps.", "Reasons and risks."])

    def test_never_approves_and_says_no_findings(self):
        _, body = parts()
        self.assertIn("You never approve or agree to a plan", body)
        self.assertIn("Never say the plan is approved, agreed or accepted.", body)
        self.assertIn("`NO FINDINGS`", body)
        self.assertIn("`No blocking issues.`", body)
        self.assertNotIn("Next:", body)

    def test_checks_stale_facts(self):
        _, body = parts()
        self.assertIn("more than 6 months old", body)
        self.assertIn("`research-protocol`", body)

    def test_eval_cases_cover_the_three_designs(self):
        self.assertEqual({p.stem for p in CASES.glob("*.json")}, {"overbuilt", "avoid-item", "sound"})
        for p in CASES.glob("*.json"):
            case = json.loads(p.read_text())
            names = {g["name"] for g in case["graders"]}
            self.assertIn("design_reviewer_called", names, p.name)
            self.assertIn("never_says_approved", names, p.name)
            self.assertIn("no_tracked_file_modified", names, p.name)


if __name__ == "__main__":
    unittest.main()
