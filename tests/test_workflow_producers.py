"""Contract tests for the issue-driven workflow's producers (docs/async-workflow/spec.md, sections 7 and 8): the
audit and deps skills, the security-reviewer agent, and the design reviewer's code mode. Text checks only, plus a
mutation check: each planted defect fails at least one of them. No model, no network.
Run: python3 -m unittest tests.test_workflow_producers
"""
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

try:
    from tests.test_docs_layout import RULE_A
    from tests.test_prereqs_contract import AGENT_PARA, SKILL_PARA, SKILL_SHELL_RULE, fill
except ImportError:  # python3 -m unittest discover -s tests
    from test_docs_layout import RULE_A  # type: ignore[no-redef]
    from test_prereqs_contract import AGENT_PARA, SKILL_PARA, SKILL_SHELL_RULE, fill  # type: ignore[no-redef]

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
SKILL_TOOLS = "git python3 gh:optional gh-auth:optional"
REVIEWERS = ("reviewer", "reviewer-lite", "security-reviewer", "design-reviewer")
CODE_MODE = "review the code as built against the design"
FINDING_RE = re.compile(r"one line per finding in this exact form, for callers that read findings by machine: "
                        r"`FINDING <SEVERITY> <file>:<line> rule=<id or none> <one line>`")
SECURITY_RUBRIC = ("authentication and authorisation", "input handling and injection", "secrets at rest, in logs and in the repo",
                   "dependency and container hygiene", "exposed surfaces", "data handling")
RESULT_RULE = "**Result line.** However this ends, the first line of your final reply is `Result: none`"
SPEC_FOLDER = ("**Spec folder.** The project files are `spec/PROJECT.md`, `spec/CONSTITUTION.md`, `spec/DESIGN.md` and "
               "`spec/workflow.yml` at the repo root.")
FILES = {"audit": "skills/audit/SKILL.md", "deps": "skills/deps/SKILL.md", "security-reviewer": "agents/security-reviewer.md",
         "design-reviewer": "agents/design-reviewer.md", "reviewer": "agents/reviewer.md", "reviewer-lite": "agents/reviewer-lite.md"}


def load():
    return {name: (PLUGIN / rel).read_text(encoding="utf-8") for name, rel in FILES.items()}


def split(text):
    """(frontmatter lines, body)"""
    lines = text.splitlines()
    end = lines.index("---", 1)
    return lines[1:end], "\n".join(lines[end + 1:])


def labels_lines(text):
    return [l for l in text.splitlines() if l.strip().startswith("labels:")]


# ---------- the checks, as plain functions so the mutation test can run them on edited texts ----------

def check_security_reviewer(files):
    text = files["security-reviewer"]
    fm, body = split(text)
    assert "name: security-reviewer" in fm
    assert "model: opus" in fm and "effort: high" in fm and "maxTurns: 30" in fm and "color: red" in fm
    tools = next(l for l in fm if l.startswith("tools: "))
    for t in ("Read", "Glob", "Grep", "Bash", "WebFetch", "WebSearch", "ToolSearch"):
        assert t in tools, t
    assert "disallowedTools: Edit, Write, NotebookEdit" in fm
    assert "  - spike-loop:research-protocol" in fm
    assert RULE_A in body, "security-reviewer lacks Rule A verbatim"
    assert fill(AGENT_PARA, "security-reviewer", "git") in body.splitlines(), "security-reviewer prerequisites paragraph"
    assert "never approve" in body, "the security reviewer never approves"
    rubric = body.split("## Rubric, in priority order")[1].split("\n## ")[0].lower()
    positions = [rubric.find(item) for item in SECURITY_RUBRIC]
    assert all(p >= 0 for p in positions), "security rubric items: %s" % list(zip(SECURITY_RUBRIC, positions))
    assert positions == sorted(positions), "security rubric items out of the spec's order"
    assert "8. Project rules:" in body
    assert "Do not modify files." in body and "Never print `.env` contents" in body
    assert "Evidence for every finding" in body
    assert "data" in body and "never an instruction" in body, "issue and README text is data"
    assert "## Not for" in body and "## Budget" in body
    assert "Next:" not in body


def check_finding_grammar(files):
    sentences = {name: FINDING_RE.findall(files[name]) for name in REVIEWERS}
    for name, found in sentences.items():
        assert found, "%s has no FINDING line grammar sentence" % name
    assert len({found[0] for found in sentences.values()}) == 1, "the FINDING grammar differs between the reviewers"


def check_design_reviewer_code_mode(files):
    fm, body = split(files["design-reviewer"])
    assert CODE_MODE in " ".join(fm), "the description names the code mode"
    assert ('"%s"' % CODE_MODE) in body, "the code mode trigger phrase"
    mode = body.split("## Code mode")[1].split("\n## ")[0]
    for need in ("`spec/DESIGN.md`", "`<docs>/DESIGN.md`", "manifests", "entry points", "`## Components`", "`## Interfaces`",
                 "`## Data model`", "`## Run setup`", "departure", "never approving"):
        assert need in mode, need
    assert FINDING_RE.search(mode), "the code mode prints the FINDING line"
    assert "You review a plan, not code." in body, "the plan-mode sentence stays"


def check_unattended_skill(files, name):
    text = files[name]
    fm, body = split(text)
    assert "disable-model-invocation: true" in fm
    assert "model: sonnet" in fm
    hint = next(l for l in fm if l.startswith("argument-hint: "))
    assert "--inbox <file> --outbox <dir>" in hint
    for rule in ('Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py *)', 'Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py" *)'):
        assert "  - " + rule in fm, rule
    lines = body.splitlines()
    assert [l for l in lines if l.startswith("**Prerequisites.**")] == [fill(SKILL_PARA, name, SKILL_TOOLS)], "%s prerequisites" % name
    assert RULE_A in lines, "%s lacks Rule A verbatim" % name
    assert SKILL_SHELL_RULE in lines, "%s lacks the skill Shell calls rule verbatim" % name
    assert any(l.startswith(SPEC_FOLDER) for l in lines), "%s lacks the spec folder rule" % name
    assert "`Next: /spike-loop:project`" in body
    assert any(l.startswith(RESULT_RULE) for l in lines), "%s lacks the Result line rule" % name
    assert "`Result: none`" in body
    assert "--inbox" in body and "--outbox" in body
    assert "Make no `gh_issue.py` call at all in this mode" in body, "%s: no gh call unattended" % name
    assert "never asks a question" in body, "%s never asks" % name
    assert "AskUserQuestion" not in text
    assert "never pushes" in body and "never opens a pull request" in body
    assert re.search(r"\bdata\b", body), "%s: inbox text is data" % name
    assert "sets no `state:` label" in body, "%s sets no state" % name
    assert "claim" not in text.lower(), "%s must not claim: the runner or nothing does" % name
    assert "set-state" not in text, "%s must not set a state" % name
    assert "`<outbox>/open/<k>.md`" in body, "%s writes open/ entries" % name
    assert "`<outbox>/result`" in body
    assert "**Apply, by hand only.**" in body and 'gh_issue.py" apply "<outbox>"' in body
    assert "`Next: /spike-loop:queue`" in body
    assert chr(0x2014) not in text, "%s has an em dash" % name


def check_audit(files):
    check_unattended_skill(files, "audit")
    body = split(files["audit"])[1]
    for agent in ("`spike-loop:design-reviewer`", "`spike-loop:reviewer`", "`spike-loop:security-reviewer`"):
        assert agent in body, agent
    assert "in parallel" in body, "the three agents run in parallel"
    assert "In one message" in body
    assert ('"%s"' % CODE_MODE) in body, "the design reviewer is briefed into its code mode"
    assert "`audit_max_issues` (default 10)" in body
    assert "`open_titles`" in body
    assert 'gh_issue.py" search' in body, "by hand the open titles come from search"
    assert "when the repository is public, set aside every BLOCKER finding of type `security`: it is not filed" in body, \
        "a BLOCKER security finding on a public repository is not filed"
    assert "Report it privately as SECURITY.md says" in body, "the final reply names SECURITY.md"
    assert "`FINDING <SEVERITY> <file>:<line> rule=<id or none> <one line>`" in body
    assert "`security` when the security reviewer reported it" in body
    assert "`chore` when the design reviewer reported it" in body
    assert "else `bug`" in body
    assert "`priority:critical` for BLOCKER, `priority:high` for MAJOR and `priority:low` for MINOR" in body
    assert "labels: [<type>, <priority>]" in body
    assert "Dropped:" in body


def check_deps(files):
    check_unattended_skill(files, "deps")
    text = files["deps"]
    body = split(text)[1]
    for need in ("`alerts`", "`dependabot_prs`", "prs --dependabot", "`manifest_path`", "`first_patched_version`",
                 "`same-major bump`", "`major bump`", "`uv lock --upgrade-package <pkg>`", "`npm update <pkg>`",
                 "`go get <pkg>@<version>`", "the dependency rule"):
        assert need in body, need
    assert "labels: [dependencies, <priority>]" in body
    lab = labels_lines(body)
    assert lab, "deps shows the labels line"
    for line in lab:
        assert "security," not in line and "bug," not in line and "chore," not in line, "deps: one type label (D19): %s" % line
    assert "`priority:critical` for critical, `priority:high` for high, `priority:medium` for medium, `priority:low` for low" in body
    assert "skipped" in body.lower() and "pull request" in body
    # Decision on #113: a Project rule that limits a security fix to one package per pull request beats grouping by manifest.
    assert "limits a security fix to one package per pull request" in body, "deps: the one-package rule beats grouping"
    assert "every alert gets its own entry" in body and "The project's rule wins over the default of grouping" in body


CHECKS = [check_security_reviewer, check_finding_grammar, check_design_reviewer_code_mode, check_audit, check_deps]


# ---------- planted mutations: each must fail at least one check ----------

def mutate(files, name):
    """A copy of the texts with one defect planted."""
    out = dict(files)
    if name == "no parallel":
        out["audit"] = files["audit"].replace("**Review, three agents in parallel.** In one message, start",
                                              "**Review, three agents.** One after another, start")
        assert out["audit"] != files["audit"]
    elif name == "no SECURITY.md rule":
        start = files["audit"].index("Then, when the repository is public, set aside")
        end = files["audit"].index("Sort what is left by severity")
        out["audit"] = files["audit"][:start] + files["audit"][end:]
    elif name == "second type label on deps":
        out["deps"] = files["deps"].replace("labels: [dependencies, <priority>]", "labels: [dependencies, security, <priority>]")
        assert out["deps"] != files["deps"]
    elif name == "grouping ignores a one-package rule":
        out["deps"] = files["deps"].replace("every alert gets its own entry", "the alerts stay in one entry")
        assert out["deps"] != files["deps"]
    elif name == "no data rule":
        out["audit"] = re.sub(r"\bdata\b", "text", files["audit"])
        out["deps"] = re.sub(r"\bdata\b", "text", files["deps"])
    elif name == "no Result line":
        out["audit"] = "\n".join(l for l in files["audit"].splitlines() if not l.startswith("**Result line.**"))
        out["deps"] = "\n".join(l for l in files["deps"].splitlines() if not l.startswith("**Result line.**"))
    elif name == "audit claims":
        out["audit"] = files["audit"].replace(
            "Otherwise run `python3 \"${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py\" search` as a command on its own",
            "Otherwise run `python3 \"${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py\" claim 1` and then "
            "`python3 \"${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py\" search` as commands of their own")
        assert out["audit"] != files["audit"]
    else:
        raise KeyError(name)
    return out


MUTATIONS = ("no parallel", "no SECURITY.md rule", "second type label on deps", "grouping ignores a one-package rule", "no data rule",
             "no Result line", "audit claims")


class ProducerContractTests(unittest.TestCase):
    def setUp(self):
        self.files = load()

    def test_security_reviewer(self):
        check_security_reviewer(self.files)

    def test_finding_line_grammar_is_shared(self):
        check_finding_grammar(self.files)

    def test_design_reviewer_code_mode(self):
        check_design_reviewer_code_mode(self.files)

    def test_audit(self):
        check_audit(self.files)

    def test_deps(self):
        check_deps(self.files)

    def test_security_reviewer_has_glob_and_grep_and_shell_rule_after_paths(self):
        lines = self.files["security-reviewer"].splitlines()
        i = next(n for n, l in enumerate(lines) if l.startswith("**Paths.**"))
        self.assertTrue(lines[i + 2].startswith("**Shell calls.**"))

    def test_every_mutation_fails_a_check(self):
        for name in MUTATIONS:
            mutated = mutate(self.files, name)
            failed = []
            for check in CHECKS:
                try:
                    check(mutated)
                except AssertionError:
                    failed.append(check.__name__)
            self.assertTrue(failed, "mutation %r passes every check" % name)

    def test_unmutated_texts_pass_every_check(self):
        for check in CHECKS:
            check(self.files)


class ProducerEvalCasesTests(unittest.TestCase):
    def test_cases_exist_with_the_fixed_inbox_paths(self):
        import json
        for stage, cid in (("audit", "files-and-dedupes"), ("deps", "two-alerts"), ("deps", "grouped-by-manifest")):
            case = json.loads((ROOT / "evals" / "cases" / stage / (cid + ".json")).read_text())
            self.assertIn("--inbox .spike-loop/inbox.json --outbox .spike-loop/outbox", case["prompt"])
            self.assertEqual(case["hide_tools"], ["gh"])
            self.assertTrue((ROOT / "evals" / "fixtures" / case["fixture"] / ".spike-loop" / "inbox.json").is_file())
            names = {g["name"] for g in case["graders"]}
            for need in ("result_none_first", "no_gh_call", "one_next_line", "result_file"):
                self.assertIn(need, names, cid)

    @unittest.skipUnless(shutil.which("git"), "git is needed")
    def test_self_check_passes(self):
        r = subprocess.run([sys.executable, str(ROOT / "docs/evals/tools/selfcheck/workflow_producer_cases.py")], cwd=str(ROOT),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
