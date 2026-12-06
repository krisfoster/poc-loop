"""Contract tests for the issue-driven workflow's two interactive spec skills, `project` and `design`
(docs/async-workflow/spec.md, section 7), and the templates they write from. Text checks only: they show
the skills say the right thing, not that a model follows them. A mutation check plants five defects in the
texts and asserts each fails at least one check. Run: python3 -m unittest tests.test_workflow_project_skills
"""
import re
import unittest
from pathlib import Path
from typing import Callable, Dict, List, Tuple

from tests.test_docs_layout import RULE_A, RULE_B
from tests.test_prereqs_contract import SKILL_PARA, SKILL_SHELL_RULE, fill

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "spike-loop"
FILES = {
    "project": PLUGIN / "skills" / "project" / "SKILL.md",
    "design": PLUGIN / "skills" / "design" / "SKILL.md",
    "tpl_project": PLUGIN / "templates" / "PROJECT.md",
    "tpl_claude": PLUGIN / "templates" / "CLAUDE-section.md",
}
TOOLS = "git python3:optional"
GRANTS = [
    "Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs *)", 'Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" *)',
    "Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution *)", 'Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution" *)',
    "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py *)", 'Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py" *)',
]
CLAUDE_SECTION = ("Project spec: `spec/`. All paths are relative to the repo root. At session start read `spec/PROJECT.md`, "
                  "`spec/DESIGN.md` and the Project rules in `spec/CONSTITUTION.md`. Work is tracked as GitHub issues with state "
                  "labels (`docs/issues.md` of the spike-loop plugin): never set or remove a `state:` or `in-progress` label by hand "
                  "except to unblock an issue. Follow `spec/CONSTITUTION.md`: its tooling, its tests and its Project rules. "
                  "Decisions after the design is agreed are ADRs under `spec/adr/`.")
VERSION_HEADER = "Version: 0.1.0 | Ratified: <YYYY-MM-DD> | Last updated: <YYYY-MM-DD> | Changes: initial"
ADR_SENTENCE = "A rule changes only through an ADR in spec/adr/."
NEVER_OVERWRITE = "Never overwrite `spec/PROJECT.md`: if it exists, stop and say so"
SHAPE_AGREEMENT = "Only the user's explicit agreement to the Shape as it now stands ends the loop."
DESIGN_AGREEMENT = "Only the user's explicit agreement to the design as it now stands ends the loop."
RULES_AGREEMENT = "Only the user's explicit agreement to the rules as they now stand writes them."
PROJECT_HEADER = ("Started: <YYYY-MM-DD HH:MM> | Visibility: <private or public> | Language: <python, node, go or none> | "
                  "Dir: <. or a subdirectory> | Base: <full sha or empty>")
SHAPE_LINES = ["Shape: proposed, not agreed", "- Job: <kind of job, from the guide's table>", "- Framework: <choice, and why>",
               "- Datastore: <choice or none, and why>", "- Runs: <how it runs, and why>",
               "- Ruled out: <what was ruled out, and why, or none>", "- Open questions: <questions for the user, or none>"]
DESIGN_HEADINGS = ["## Components", "## Data model", "## Interfaces", "## Run setup", "## Decisions",
                   "## Risks and how to test them", "## Candidate epics"]


def tree() -> Dict[str, str]:
    return {k: p.read_text(encoding="utf-8") for k, p in FILES.items()}


def front(text: str) -> List[str]:
    lines = text.splitlines()
    return lines[1:lines.index("---", 1)]


def body(text: str) -> str:
    lines = text.splitlines()
    return "\n".join(lines[lines.index("---", 1) + 1:])


def template(text: str, name: str) -> str:
    return text.split("### %s" % name)[1].split("````", 1)[1].split("\n", 1)[1].split("````")[0]


def step(text: str, n: int) -> str:
    return next(l for l in text.splitlines() if l.startswith("%d. " % n))


def quoted(text: str, start: str) -> str:
    return next((l[2:] for l in text.splitlines() if l.startswith("> " + start)), "")


# Each check takes the tree and raises AssertionError. The TestCase runs them on the real files; the mutation
# test runs them on mutated copies and expects each mutation to fail at least one of them.
Check = Callable[[Dict[str, str]], None]
CHECKS: List[Tuple[str, Check]] = []


def check(fn: Check) -> Check:
    CHECKS.append((fn.__name__, fn))
    return fn


def _in(hay: str, needle: str, where: str) -> None:
    if needle not in hay:
        raise AssertionError("%s lacks %r" % (where, needle[:90]))


def _not_in(hay: str, needle: str, where: str) -> None:
    if needle in hay:
        raise AssertionError("%s must not contain %r" % (where, needle[:90]))


@check
def frontmatter(t: Dict[str, str]) -> None:
    for name in ("project", "design"):
        fm = front(t[name])
        for line in ("name: %s" % name, "disable-model-invocation: true", "model: opus", "effort: medium"):
            if line not in fm:
                raise AssertionError("%s frontmatter lacks %r" % (name, line))
        if not any(l.startswith("argument-hint: ") for l in fm):
            raise AssertionError("%s has no argument-hint" % name)


@check
def allowed_tools_pairs(t: Dict[str, str]) -> None:
    for name in ("project", "design"):
        fm = front(t[name])
        listed = [l[4:] for l in fm[fm.index("allowed-tools:") + 1:] if l.startswith("  - ")]
        for rule in GRANTS:
            if rule not in listed:
                raise AssertionError("%s does not pre-approve %s" % (name, rule))


@check
def prerequisites_paragraph(t: Dict[str, str]) -> None:
    for name in ("project", "design"):
        got = [l for l in body(t[name]).splitlines() if l.startswith("**Prerequisites.**")]
        if got != [fill(SKILL_PARA, name, TOOLS)]:
            raise AssertionError("%s prerequisites paragraph is not SKILL_PARA for %r" % (name, TOOLS))


@check
def paths_and_shell_rules_verbatim(t: Dict[str, str]) -> None:
    for name in ("project", "design"):
        lines = t[name].splitlines()
        _in(t[name], RULE_A, name)
        _in(t[name], SKILL_SHELL_RULE, name)
        anchor = next(i for i, l in enumerate(lines) if l.startswith("**Paths.**"))
        if lines[anchor + 2] != SKILL_SHELL_RULE:
            raise AssertionError("%s: the Shell calls rule does not follow Paths" % name)
        _not_in(t[name], RULE_B, name)  # the PoC docs-folder rule is not for the spec/ skills


@check
def spec_folder_rule_and_no_commit(t: Dict[str, str]) -> None:
    for name in ("project", "design"):
        _in(t[name], "**Spec folder.** The project files are `spec/PROJECT.md`, `spec/CONSTITUTION.md`, `spec/DESIGN.md` and `spec/workflow.yml` at the repo root", name)
        _in(t[name], "writes nothing outside `spec/` and `CLAUDE.md` at the repo root", name)
        _in(t[name], "never commits", name)
        _in(t[name], "Do not commit", name)
    _in(t["design"], "If `spec/PROJECT.md` is missing, say so and end with `Next: /spike-loop:project`", "design")


@check
def project_never_overwrites(t: Dict[str, str]) -> None:
    s = step(t["project"], 2)
    _in(s, NEVER_OVERWRITE, "project step 2")
    _in(s, "`Shape: proposed, not agreed`", "project step 2")
    _in(s, "go straight to step 7 and write nothing else", "project step 2")


@check
def project_constitution_and_version_header(t: Dict[str, str]) -> None:
    s = step(t["project"], 5)
    _in(s, 'run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution" <language> "<root>/spec/CONSTITUTION.md"` as a command on its own', "project step 5")
    _in(s, "never overwrites one that exists", "project step 5")
    _in(s, "append the Project rules block from the templates below to the end of `<root>/spec/CONSTITUTION.md` with Edit", "project step 5")
    rules = template(t["project"], "Project rules")
    _in(rules, "## Project rules", "Project rules template")
    _in(rules, VERSION_HEADER, "Project rules template")
    _in(rules, ADR_SENTENCE, "Project rules template")
    _in(rules, "No rules yet.", "Project rules template")
    if re.search(r"(?m)^- P\d+\.\d+", rules):
        raise AssertionError("the Project rules template must hold no rule")


@check
def project_copies_workflow_yml(t: Dict[str, str]) -> None:
    s = step(t["project"], 5)
    _in(s, "read `${CLAUDE_PLUGIN_ROOT}/templates/workflow.yml` with the Read tool and write it unchanged to `<root>/spec/workflow.yml` with the Write tool", "project step 5")
    _in(s, "never overwrite it", "project step 5")


@check
def project_claude_section_equals_template(t: Dict[str, str]) -> None:
    if t["tpl_claude"].strip() != CLAUDE_SECTION:
        raise AssertionError("templates/CLAUDE-section.md differs from the agreed text")
    if quoted(t["project"], "Project spec:") != CLAUDE_SECTION:
        raise AssertionError("project step 6 does not quote the CLAUDE.md section verbatim")
    _in(step(t["project"], 6), "**Wire in.**", "project step 6")
    _in(step(t["project"], 6), "${CLAUDE_PLUGIN_ROOT}/templates/CLAUDE-section.md", "project step 6")


@check
def project_from_poc_on_one_line(t: Dict[str, str]) -> None:
    lines = [l for l in t["project"].splitlines() if "poc-spec/POC.md" in l]
    if len(lines) != 1:
        raise AssertionError("project must name poc-spec/POC.md on exactly one line, found %d" % len(lines))
    for need in ("Only with `--from-poc`", "`poc-spec/DESIGN.md`", "`SUMMARY.md` (at the repo root)", "default", "`poc-spec/` is never changed"):
        _in(lines[0], need, "project step 3")
    _not_in(t["project"], "poc-spec/SUMMARY.md", "project")


@check
def project_template_header_and_shape(t: Dict[str, str]) -> None:
    for where, text in (("templates/PROJECT.md", t["tpl_project"]), ("project skill template", template(t["project"], "PROJECT.md"))):
        _in(text, "# Project: <short title>", where)
        _in(text, PROJECT_HEADER, where)
        for h in ("## Goals", "## Users", "## Non-goals", "## Constraints", "## Shape"):
            _in(text, "\n%s\n" % h, where)
        for line in SHAPE_LINES:
            _in(text, line, where)
    if t["tpl_project"].strip() != template(t["project"], "PROJECT.md").strip():
        raise AssertionError("templates/PROJECT.md and the skill's PROJECT.md template differ")
    shape = template(PLUGIN.joinpath("skills", "poc-start", "SKILL.md").read_text(encoding="utf-8"), "Shape")
    if t["tpl_project"].split("## Shape\n", 1)[1].strip() != shape.split("## Shape\n", 1)[1].strip():
        raise AssertionError("the PROJECT.md Shape block differs from poc-start's Shape template")


@check
def project_shape_loop(t: Dict[str, str]) -> None:
    s = t["project"]
    for need in ("- **Read.**", "- **Propose.**", "- **Revise.**", "- **Review.**", "- **Agree.**", "- **Stopping part-way.**",
                 "${CLAUDE_PLUGIN_ROOT}/architecture/<language>.md", 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py"',
                 "call the `spike-loop:design-reviewer` agent through the Agent tool", SHAPE_AGREEMENT,
                 "Skip the review only when the user says so explicitly",
                 "`Shape agreed: <YYYY-MM-DD HH:MM> | Review: <result>`", "`skipped by user`",
                 "`Next: reply with changes to the Shape, or say it is ready for review`",
                 "`Next: reply with changes to the Shape, or say you agree to it`"):
        _in(s, need, "project step 7")
    _not_in(s, "poc-checkpoint", "project")
    _not_in(s, "LOG.md", "project")


@check
def project_next_is_design(t: Dict[str, str]) -> None:
    _in(step(t["project"], 8), "`Next: /spike-loop:design`", "project step 8")
    _in(step(t["project"], 8), "Do not commit", "project step 8")


@check
def design_template_ends_with_candidate_epics(t: Dict[str, str]) -> None:
    tpl = template(t["design"], "DESIGN.md")
    heads = [l for l in tpl.splitlines() if l.startswith("## ")]
    if heads != DESIGN_HEADINGS:
        raise AssertionError("design template headings are %r" % heads)
    _in(tpl, "Design: proposed, not agreed\nShape: <the Shape agreed line, copied>", "design template")
    _in(tpl, "## Candidate epics\n1. <title>: <one sentence>, realises <design sections>", "design template")
    _not_in(t["design"], "## Build plan", "design")
    _not_in(t["design"], "poc-build", "design")
    s = step(t["design"], 5)
    _in(s, "The last section is `## Candidate epics`", "design step 5")
    _in(s, "`<title>: <one sentence>, realises <design sections>`", "design step 5")


@check
def design_project_rules_step(t: Dict[str, str]) -> None:
    s = step(t["design"], 9)
    _in(s, "**Project rules.**", "design step 9")
    for need in ("one numbered rule per decision that does", "`P<article>.<n>`", "`### Article 1: Data`", "`### Article 2: Interfaces`",
                 "`### Article 3: Running`", "`### Article 4: Security`", "`- P<article>.<n>: <rule>`", RULES_AGREEMENT,
                 "edit `<root>/spec/CONSTITUTION.md` with Edit", "under `## Project rules`", "replace `No rules yet.`",
                 "bump `Version:` to `1.0.0`", "set `Last updated:` to today's date", "Keep the sentence that a rule changes only through an ADR"):
        _in(s, need, "design step 9")


@check
def design_status_lines_and_pivot_by_hand(t: Dict[str, str]) -> None:
    d = t["design"]
    for need in ("- `Design: proposed, not agreed`: being written or revised.",
                 "- `Design: proposed, not agreed (reopened: <sections>)`: agreed once, then a pivot reopened the named sections.",
                 "- `Design agreed: <YYYY-MM-DD HH:MM> | Review: <result>`: agreed.",
                 "a pivot is recorded by hand", "goes through an ADR under `spec/adr/`, written by `/spike-loop:answer` or by hand"):
        _in(d, need, "design")
    _not_in(d, "poc-checkpoint", "design")
    _not_in(d, "LOG.md", "design")
    s = step(d, 2)
    _in(s, "`Next: /spike-loop:project continue the Shape`", "design step 2")
    _in(s, "`Next: /spike-loop:project to agree the Shape`", "design step 2")
    for line in d.splitlines():  # the answer skill is named only on lines without a Next: rule, which must name real commands
        if "/spike-loop:answer" in line and "Next:" in line:
            raise AssertionError("design names /spike-loop:answer on a Next: line")


@check
def design_loop_and_agreement(t: Dict[str, str]) -> None:
    d = t["design"]
    for need in ("call the `spike-loop:design-reviewer` agent through the Agent tool with `model: opus`", DESIGN_AGREEMENT,
                 "Skip the review only when the user says so explicitly",
                 "`Design agreed: <YYYY-MM-DD HH:MM> | Review: <result>`", "`skipped by user`",
                 "`Next: reply with changes to the design, or say it is ready for review`",
                 "`Next: reply with changes to the design, or say you agree to it`"):
        _in(d, need, "design")


@check
def design_next_is_the_first_epic(t: Dict[str, str]) -> None:
    _in(step(t["design"], 10), "`Next: /spike-loop:epic 1`", "design step 10")
    agreed = next(l for l in t["design"].splitlines() if l.startswith("   - `Design agreed:`: "))
    _in(agreed, "`Next: /spike-loop:epic 1`", "design step 3, the agreed case")
    _in(agreed, "still says `No rules yet`, go to step 9", "design step 3, the agreed case")


@check
def no_em_dash(t: Dict[str, str]) -> None:
    for name, text in t.items():
        _not_in(text, chr(0x2014), name)  # an em dash, spelled out so this file holds none


# Mutations: (label, function that returns the mutated tree). Each must fail at least one check.
def _mut(key: str, old: str, new: str) -> Callable[[Dict[str, str]], Dict[str, str]]:
    def apply(t: Dict[str, str]) -> Dict[str, str]:
        if old not in t[key]:
            raise AssertionError("mutation target %r not in %s" % (old[:60], key))
        out = dict(t)
        out[key] = t[key].replace(old, new)
        return out
    return apply


MUTATIONS = [
    ("drop the never-overwrite rule", _mut("project", NEVER_OVERWRITE, "If it exists, overwrite it")),
    ("drop Candidate epics", _mut("design", "## Candidate epics\n1. <title>: <one sentence>, realises <design sections>",
                                  "## Build plan\n1. <task> | done when <condition>")),
    ("drop the version bump", _mut("design", "bump `Version:` to `1.0.0`", "leave `Version:` as it is")),
    ("weaken agreement to 'when the user seems happy'", _mut("design", DESIGN_AGREEMENT, "When the user seems happy, the loop ends.")),
    ("drop the CLAUDE.md section", _mut("project", "> " + CLAUDE_SECTION + "\n", "")),
]


def mutate(t: Dict[str, str], label: str) -> Dict[str, str]:
    return dict(MUTATIONS)[label](t)


def failures(t: Dict[str, str]) -> List[str]:
    out = []
    for name, fn in CHECKS:
        try:
            fn(t)
        except AssertionError as e:
            out.append("%s: %s" % (name, e))
    return out


class WorkflowProjectSkillsTest(unittest.TestCase):
    def test_files_exist(self):
        for name, p in FILES.items():
            self.assertTrue(p.is_file(), name)

    def test_every_check_passes_on_the_real_files(self):
        self.assertEqual(failures(tree()), [])

    def test_mutation_check(self):
        t = tree()
        self.assertEqual(len(MUTATIONS), 5)
        for label, _ in MUTATIONS:
            failed = failures(mutate(t, label))
            self.assertTrue(failed, "mutation %r passed every check" % label)


# One named test per check, so a failure names the rule.
for _name, _fn in CHECKS:
    setattr(WorkflowProjectSkillsTest, "test_" + _name, (lambda fn: lambda self: fn(tree()))(_fn))


if __name__ == "__main__":
    unittest.main()
