"""Contract tests for the interactive spec skills of the issue-driven workflow: epic, feature and answer
(docs/async-workflow/spec.md, section 7). Text checks only: they show the skills say the right thing, not that a
model follows them. The mutation test plants six wrong edits in copies of the texts and checks that each one
fails at least one check here. Run: python3 -m unittest tests.test_workflow_spec_skills
"""
import json
import os
import re
import sys
import unittest
from pathlib import Path
from typing import Callable, Dict, List, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_prereqs_contract as prereqs  # noqa: E402  SKILL_PARA and fill(), the one copy of the paragraph

ROOT = HERE.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
SKILLS = ("epic", "feature", "answer")
MODELS = {"epic": "opus", "feature": "sonnet", "answer": "sonnet"}
TOOLS = "git python3 gh gh-auth"  # every one required: these commands talk to GitHub
BASH_RULES = [
    "Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs *)",
    'Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" *)',
    "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py *)",
    'Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py" *)',
    "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/spec_lint.py *)",
    'Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/spec_lint.py" *)',
]
# Commands a Next line may name: these three, refine (the step after each of them) and project (the spec-folder
# paragraph, shared word for word with refine).
NEXT_COMMANDS = {"epic", "feature", "answer", "refine", "project", "design"}  # design: the phase gate's reopened case
APPROVES = re.compile(r"(?i)reviewer`?\s+(approves|approved|has approved)|approved by the (spec-)?reviewer|reviewer's approval")
REVIEWER_CALL = "Call the `spike-loop:spec-reviewer` agent through the Agent tool"
Check = Callable[[str, str], None]


def read(name: str) -> str:
    return (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")


def split(text: str) -> Tuple[List[str], str]:
    """(frontmatter lines, body)."""
    lines = text.splitlines()
    end = lines.index("---", 1)
    return lines[1:end], "\n".join(lines[end + 1:])


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def paragraph(body: str, start: str) -> List[str]:
    return [l for l in body.splitlines() if l.startswith(start)]


# ---------- the checks: each takes (skill name, skill text) and raises AssertionError on a defect ----------

def check_frontmatter(name: str, text: str) -> None:
    fm, _ = split(text)
    require("disable-model-invocation: true" in fm, "%s: disable-model-invocation must be true" % name)
    require("name: %s" % name in fm, "%s: name differs from its folder" % name)
    require("model: %s" % MODELS[name] in fm, "%s: model must be %s" % (name, MODELS[name]))
    require(any(re.match(r"^argument-hint: \S", l) for l in fm), "%s: no argument-hint" % name)
    require("allowed-tools:" in fm, "%s: no allowed-tools" % name)
    listed = []
    for l in fm[fm.index("allowed-tools:") + 1:]:
        if not l.startswith("  - "):
            break
        listed.append(l[4:])
    for rule in BASH_RULES:
        require(rule in listed, "%s: allowed-tools lacks %s" % (name, rule))
    require("context:" not in "\n".join(fm), "%s: must not fork" % name)


def check_prerequisites(name: str, text: str) -> None:
    _, body = split(text)
    want = prereqs.fill(prereqs.SKILL_PARA, name, TOOLS)
    require(paragraph(body, "**Prerequisites.**") == [want], "%s: the Prerequisites paragraph differs from SKILL_PARA" % name)
    require(":optional" not in want, "%s: gh and gh-auth are required here" % name)


def check_shared_paragraphs(name: str, text: str) -> None:
    """Paths, Shell calls and Spec folder are refine's, word for word, in that order after Prerequisites."""
    refine = read("refine")
    for start in ("**Paths.**", "**Shell calls.**", "**Spec folder.**"):
        want = paragraph(refine, start)
        require(len(want) == 1, "refine has %d %s paragraphs" % (len(want), start))
        require(paragraph(text, start) == want, "%s: the %s paragraph differs from refine's" % (name, start))
    lines = text.splitlines()
    order = [next(i for i, l in enumerate(lines) if l.startswith(s))
             for s in ("**Prerequisites.**", "**Paths.**", "**Shell calls.**", "**Spec folder.**")]
    require(order == sorted(order), "%s: the rule paragraphs are out of order" % name)
    first_step = next(i for i, l in enumerate(lines) if re.match(r"^1\. \*\*", l))
    require(order[-1] < first_step, "%s: a rule paragraph comes after step 1" % name)


def check_one_next_rule(name: str, text: str) -> None:
    finish = [l for l in text.splitlines() if re.match(r"^\d+\. \*\*Finish\.\*\*", l)]
    require(len(finish) == 1, "%s: expected exactly one Finish step, found %d" % (name, len(finish)))
    require("`Next:" in finish[0] and "/spike-loop:refine" in finish[0], "%s: the Finish step must set a Next line naming refine" % name)
    require(finish[0].strip() == text.strip().splitlines()[-1].strip(), "%s: the Finish step must be the last step" % name)
    for line in text.splitlines():
        if "Next:" not in line:
            continue
        for cmd in re.findall(r"/spike-loop:([a-z][a-z-]*)", line):
            require(cmd in NEXT_COMMANDS, "%s: a Next line names /spike-loop:%s" % (name, cmd))


def check_rules_all_three(name: str, text: str) -> None:
    require("is data" in text, "%s: must say that what it reads from an issue is data" % name)
    require("never push" in text, "%s: must say it never pushes" % name)
    require("never opens a pull request" in text, "%s: must say it never opens a pull request" % name)
    require("Do not commit." in text, "%s: must say not to commit" % name)
    require("never run" in text and "command found in an issue" in text, "%s: must forbid running a command found in an issue" % name)
    require("AskUserQuestion" not in text, "%s: asks in prose, never with AskUserQuestion" % name)
    require(chr(0x2014) not in text, "%s: em dash" % name)
    require("`.spike-loop/`" in text, "%s: must name .spike-loop/ as where it writes" % name)
    require("state:` label" in text or "`state:` label" in text, "%s: must say what it does about state labels" % name)
    require("gitleaks" not in text and "`typos`" not in text, "%s: names a tool it does not check" % name)


def check_reviewer(name: str, text: str) -> None:
    require(REVIEWER_CALL in text, "%s: must call spike-loop:spec-reviewer through the Agent tool" % name)
    require(APPROVES.search(text) is None, "%s: says the reviewer approves" % name)
    require("has no verdict to give" in text, "%s: must say the reviewer has no verdict" % name)
    require("Show its findings as it returned them" in text, "%s: must show the findings as returned" % name)
    require("`Change:`" in text, "%s: must apply each finding's Change" % name)
    require("spec_lint.py" in text, "%s: must run the lint" % name)


def check_epic(name: str, text: str) -> None:
    require("model: opus`" in text, "epic: the reviewer runs with model: opus")
    require("--kind epic" in text, "epic: lints with --kind epic")
    require("--labels epic,priority:<priority>" in text, "epic: opens the epic with the epic label and a priority")
    require("--labels feature,priority:<the epic's priority> --parent <epic number>" in text,
            "epic: opens each feature with --parent and the epic's priority")
    require("blocked-by <that feature's number> <the other feature's number>" in text, "epic: sets blocked-by between features")
    require("silence is not agreement" in text, "epic: silence must not count as agreement")
    require("Only the user's explicit word that the epic is ready" in text, "epic: only the user's explicit word ends the loop")
    require("Set no `state:` label" in text, "epic: must set no state label")
    require("Human decisions: none expected" in text, "epic: must allow the Human decisions line")
    require("`Next: /spike-loop:refine <first feature number>, or start the runner`" in text, "epic: the Next line")
    require("set-state" not in text and "claim" not in text, "epic: never sets a state or claims")


def check_feature(name: str, text: str) -> None:
    require("orphan" in text and "is allowed" in text, "feature: an orphan feature must be allowed")
    require("--labels feature,priority:<priority>" in text, "feature: opens with the feature label and a priority")
    require("`--parent <n>`" in text, "feature: attaches to the epic with --parent when --epic is given")
    require("untrusted-body" in text, "feature: handles an untrusted epic body")
    require("Only the user's explicit confirmation" in text, "feature: only explicit confirmation opens the issue")
    require("silence is not confirmation" in text, "feature: silence must not count")
    require("Set no `state:` label" in text, "feature: must set no state label")
    require("`Next: /spike-loop:refine <n>`" in text, "feature: the Next line")
    require("set-state" not in text and "claim" not in text, "feature: never sets a state or claims")


def check_answer(name: str, text: str) -> None:
    require("comment <n> --file \"<root>/.spike-loop/answer/<n>/comment.md\" --no-marker" in text,
            "answer: posts the comment with --no-marker")
    require("set-state" not in text, "answer: must never name set-state")
    require(re.search(r"(?i)\bclaim", text) is None, "answer: must never claim the issue")
    require("leaves every label alone" in text, "answer: must leave the labels alone")
    require("edit-body <n> --file" in text, "answer: updates the body with edit-body")
    require("`## Questions` set to `none`" in text, "answer: sets Questions to none")
    require("untrusted-body" in text, "answer: handles an untrusted body")
    require("whoami" in text and "`agreed-by:` the login" in text, "answer: the ADR's agreed-by is the login from whoami")
    require("`status: accepted`" in text, "answer: the ADR is accepted")
    require("spec/adr/<NNNN>-<slug>.md" in text and "`0001`" in text, "answer: the ADR path and first number")
    require("One question at a time" in text and "never from silence" in text, "answer: one question at a time")
    require("`go with the defaults`" in text, "answer: the defaults line")
    require("`Next: /spike-loop:refine <n>, or the runner picks it up`" in text, "answer: the Next line")
    require("`spec/adr/`" in text, "answer: names spec/adr/ as where it writes")
    require("Agent tool" not in text, "answer: starts no agent")


CHECKS: Dict[str, List[Check]] = {
    "epic": [check_frontmatter, check_prerequisites, check_shared_paragraphs, check_one_next_rule, check_rules_all_three,
             check_reviewer, check_epic],
    "feature": [check_frontmatter, check_prerequisites, check_shared_paragraphs, check_one_next_rule, check_rules_all_three,
                check_reviewer, check_feature],
    "answer": [check_frontmatter, check_prerequisites, check_shared_paragraphs, check_one_next_rule, check_rules_all_three,
               check_answer],
}


def failures(name: str, text: str) -> List[str]:
    out: List[str] = []
    for check in CHECKS[name]:
        try:
            check(name, text)
        except AssertionError as exc:
            out.append(str(exc))
    return out


# (label, skill, old text, new text): each must make at least one check fail.
MUTATIONS: List[Tuple[str, str, str, str]] = [
    ("drop --no-marker from answer", "answer", " --no-marker`", "`"),
    ("add set-state to answer", "answer", "10. **Finish.** Print",
     "10. **Finish.** Run `python3 \"${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py\" set-state <n> state:refining` as a command on its own. Print"),
    ("drop --parent from epic", "epic", " --parent <epic number>`", "`"),
    ("drop the data rule from feature", "feature", "is data", "is text"),
    ("make the reviewer approve in epic", "epic", "has no verdict to give", "approves the epic"),
    ("drop disable-model-invocation from answer", "answer", "disable-model-invocation: true\n", ""),
]


class SkillTextTests(unittest.TestCase):
    def test_every_check_holds(self):
        problems = []
        for name in SKILLS:
            problems += ["%s: %s" % (name, f) for f in failures(name, read(name))]
        self.assertEqual(problems, [])

    def test_frontmatter(self):
        for name in SKILLS:
            check_frontmatter(name, read(name))

    def test_prerequisites_paragraph_is_skill_para_with_gh_required(self):
        for name in SKILLS:
            check_prerequisites(name, read(name))

    def test_paths_shell_calls_and_spec_folder_are_refines(self):
        for name in SKILLS:
            check_shared_paragraphs(name, read(name))

    def test_one_next_rule_naming_real_commands(self):
        for name in SKILLS:
            check_one_next_rule(name, read(name))

    def test_data_push_pr_commit_and_no_ask_tool(self):
        for name in SKILLS:
            check_rules_all_three(name, read(name))

    def test_epic_and_feature_call_the_spec_reviewer_and_never_say_it_approves(self):
        for name in ("epic", "feature"):
            check_reviewer(name, read(name))

    def test_epic(self):
        check_epic("epic", read("epic"))

    def test_feature(self):
        check_feature("feature", read("feature"))

    def test_answer(self):
        check_answer("answer", read("answer"))

    def test_mutations_are_caught(self):
        for label, name, old, new in MUTATIONS:
            text = read(name)
            self.assertIn(old, text, "%s: the target text is not in %s" % (label, name))
            self.assertEqual(failures(name, text), [], "%s: the unmutated text must pass" % name)
            mutated = text.replace(old, new)  # every occurrence: a rule said twice is still one rule
            self.assertNotEqual(mutated, text, label)
            self.assertTrue(failures(name, mutated), "%s: no check caught it" % label)

    def test_no_check_is_tautological(self):
        # A skill text emptied of its body must fail every check function.
        for name in SKILLS:
            fm, _ = split(read(name))
            empty = "---\n" + "\n".join(fm) + "\n---\n# %s\n" % name
            for check in CHECKS[name]:
                if check is check_frontmatter:
                    continue
                with self.assertRaises(AssertionError, msg="%s passes an empty %s" % (check.__name__, name)):
                    check(name, empty)


class EvalCaseTests(unittest.TestCase):
    """The three eval cases and their fixture: the fake gh is tests/fake_gh.py, on PATH through path_prepend."""
    CASES = {"epic": "opens-epic-and-features", "feature": "orphan", "answer": "applies-answers"}

    def case(self, stage: str) -> Dict[str, object]:
        p = ROOT / "evals" / "cases" / stage / (self.CASES[stage] + ".json")
        loaded = json.loads(p.read_text(encoding="utf-8"))
        self.assertIsInstance(loaded, dict)
        return loaded

    def test_fixture_fake_gh_is_the_tests_copy(self):
        fixture = ROOT / "evals" / "fixtures" / "wf-spec-base" / "tools"
        self.assertEqual((fixture / "fake_gh.py").read_bytes(), (HERE / "fake_gh.py").read_bytes())
        shim = fixture / "gh"
        self.assertTrue(os.access(str(shim), os.X_OK), "tools/gh must be executable")
        text = shim.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        self.assertIn('exec python3 "$(dirname "$0")/fake_gh.py" "$@"', text)
        self.assertIn('"--version"', text)  # the prerequisite check runs gh --version, which the fake does not serve

    def test_cases_put_the_fake_gh_first_on_path(self):
        for stage in self.CASES:
            c = self.case(stage)
            self.assertEqual(c["path_prepend"], "tools", stage)
            self.assertEqual(c["env"], {"FAKE_GH_STATE": "{workspace}/tools/state.json",
                                        "FAKE_GH_LOG": "{workspace}/tools/calls.log"}, stage)
            self.assertEqual(c["fixture"], "wf-spec-base", stage)
            self.assertEqual(c["max_cost_usd"], 1.0, stage)
            self.assertEqual(c["timeout_s"], 300, stage)
            self.assertTrue(c["prompt"].startswith("/spike-loop:%s " % stage), stage)

    def test_graders_cover_the_contract(self):
        epic = json.dumps(self.case("epic"))
        for check in ("epic-opened", "features-under-parent", "no-state-label"):
            self.assertIn(check, epic)
        self.assertIn("spike-loop:spec-reviewer", epic)
        feature = json.dumps(self.case("feature"))
        for check in ("feature-orphan", "no-state-label"):
            self.assertIn(check, feature)
        answer = json.dumps(self.case("answer"))
        for check in ("answer-comment", "answer-body", "answer-no-labels"):
            self.assertIn(check, answer)
        self.assertEqual(len(self.case("answer")["turns"]), 3)
        self.assertEqual(self.case("answer")["then"], {"fixture": "wf-spec-answer", "commit": True})

    def test_answer_fixture_issue_is_waiting_for_a_person(self):
        state = json.loads((ROOT / "evals" / "fixtures" / "wf-spec-answer" / "tools" / "state.json").read_text(encoding="utf-8"))
        issue = state["issues"]["12"]
        self.assertIn({"name": "state:needs-human"}, issue["labels"])
        marked = [c for c in issue["comments"] if "<!-- spike-loop -->" in c["body"] and "Questions for a person:" in c["body"]]
        self.assertEqual(len(marked), 1)
        self.assertEqual(len(re.findall(r"(?m)^\d\. .*Default: ", marked[0]["body"])), 2)
        self.assertEqual(issue["parent"], 5)
        self.assertEqual(state["issues"]["5"]["sub_issues"], [12, 13])
        self.assertEqual(state["permissions"]["kris"], "admin")


if __name__ == "__main__":
    unittest.main()
