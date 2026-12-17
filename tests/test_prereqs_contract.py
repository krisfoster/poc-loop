"""Contract tests for the prerequisite guard in skills and agents (docs/prereqs/spec.md, Tests 3).
Run: python3 -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "spike-loop"
CHECK = 'sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs"'
RULES = ["Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs *)", 'Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" *)']
TOOLS = ("git", "python3", "gitleaks", "typos", "gh", "gh-auth", "gh-issues")

# The one list of what each command and agent checks. A change here is a design change: update the spec.
# The issue-driven workflow's unattended skills (docs/async-workflow/spec.md) list gh and gh-auth as optional: the
# runner's sandboxed session has no gh at all, and by hand a `skipped:` line for either stops the command.
SKILLS = {
    "poc-build": "git", "poc-checkpoint": "git python3:optional", "poc-debug": "git", "poc-design": "git python3:optional",
    "poc-harden": "git python3 gitleaks:optional typos:optional", "poc-help": "git python3:optional gh-issues:optional",
    "poc-log": "git python3:optional", "poc-package": "git gitleaks:optional",
    "poc-research": "git python3:optional", "poc-review": "git", "poc-sources": "python3", "poc-start": "git python3:optional",
    "poc-verify": "git",
    "refine": "git python3 gh:optional gh-auth:optional", "implement": "git python3 gh:optional gh-auth:optional",
    "queue": "git python3 gh gh-auth", "setup": "git python3 gh gh-auth",
    "project": "git python3:optional", "design": "git python3:optional",
    "epic": "git python3 gh gh-auth", "feature": "git python3 gh gh-auth", "answer": "git python3 gh gh-auth",
    "audit": "git python3 gh:optional gh-auth:optional", "deps": "git python3 gh:optional gh-auth:optional",
}
AGENTS = {
    "debugger": "git", "design-reviewer": "git", "docs": "git", "implementer": "git", "implementer-branch": "git",
    "packager": "git gitleaks:optional", "researcher": "git",
    "reviewer": "git", "reviewer-lite": "git", "security-reviewer": "git", "spec-reviewer": "git", "verifier": "git",
}
NOT_CHECKED = {"research-protocol": "preloaded into agents, never a command; the researcher agent checks git"}

SKILL_PARA = ('**Prerequisites.** Before anything else, run `%s {cmd} {tools}` as a command on its own, never joined to '
              'another with `;` or `&&`, and read its output. If the last line '
              'is `prereqs: missing ...`, print each `MISSING:` line as it is, change nothing, and end with '
              '`Next: install what is missing, then run /spike-loop:{cmd} again`. Print any `skipped:` line and leave '
              'out the step that needs that tool. If the check cannot run (refused, not found, no POSIX shell, or a '
              '`prereqs: usage error` line), say so in one line and continue: a command that needs a missing tool will fail with its own error. This '
              'check covers any agent this command starts: when you brief an agent, say "prerequisites checked".') % CHECK
AGENT_PARA = ('**Prerequisites.** Skip this if the command that started you, or your brief, says prerequisites were '
              'checked. Otherwise, before anything else, run `%s {cmd} {tools}` as a command on its own, never joined to '
              'another with `;` or `&&`, and read its output. If the last line '
              'is `prereqs: missing ...`, print each `MISSING:` line as it is, change nothing, and stop, reporting '
              'what is missing. Print any `skipped:` line and leave out the step that needs that tool. If the check '
              'cannot run (refused, not found, no POSIX shell, or a `prereqs: usage error` line), say so in one line and '
              'continue.') % CHECK

USES = {  # how a body shows it runs the tool
    "git": re.compile(r"`git |git -C|git --no-optional-locks"),
    "python3": re.compile(r"`python3 "),
    "gitleaks": re.compile(r"\bgitleaks\b"),
    "typos": re.compile(r"`typos`"),
}


def fill(template, cmd, tools):
    return template.replace("{cmd}", cmd).replace("{tools}", tools)


def path_of(name):
    p = PLUGIN / "skills" / name / "SKILL.md"
    return p if p.is_file() else PLUGIN / "agents" / ("%s.md" % name)


def split(text):
    """(frontmatter lines, body)"""
    lines = text.splitlines()
    end = lines.index("---", 1)
    return lines[1:end], "\n".join(lines[end + 1:])


def prereq_lines(body):
    return [l for l in body.splitlines() if l.startswith("**Prerequisites.**")]


class GuardTests(unittest.TestCase):
    def test_every_skill_and_agent_is_classified(self):
        skills = {d.name for d in (PLUGIN / "skills").iterdir() if (d / "SKILL.md").is_file()}
        agents = {p.stem for p in (PLUGIN / "agents").glob("*.md")}
        self.assertEqual(skills, set(SKILLS) | set(NOT_CHECKED))
        self.assertEqual(agents, set(AGENTS))

    def test_skill_paragraph_is_exact(self):
        for name, tools in SKILLS.items():
            _, body = split(path_of(name).read_text())
            got = prereq_lines(body)
            self.assertEqual(got, [fill(SKILL_PARA, name, tools)], name)

    def test_agent_paragraph_is_exact(self):
        for name, tools in AGENTS.items():
            _, body = split(path_of(name).read_text())
            self.assertEqual(prereq_lines(body), [fill(AGENT_PARA, name, tools)], name)

    def test_paragraph_comes_before_the_work(self):
        for name in list(SKILLS) + list(AGENTS):
            _, body = split(path_of(name).read_text())
            lines = body.splitlines()
            at = next(i for i, l in enumerate(lines) if l.startswith("**Prerequisites.**"))
            first_step = next((i for i, l in enumerate(lines) if re.match(r"(1\. |## Rules|\*\*Paths\.\*\*)", l)), len(lines))
            self.assertLess(at, first_step, name)

    def test_skills_pre_approve_the_checker(self):
        for name in SKILLS:
            fm, _ = split(path_of(name).read_text())
            self.assertIn("allowed-tools:", fm, name)
            i = fm.index("allowed-tools:")
            listed = []
            for l in fm[i + 1:]:
                if not l.startswith("  - "):
                    break
                listed.append(l[4:])
            for rule in RULES:
                self.assertIn(rule, listed, name)

    def test_research_protocol_is_only_preloaded_into_agents_that_check_git(self):
        users = [n for n in AGENTS if "research-protocol" in path_of(n).read_text()]
        self.assertTrue(users)
        for n in users:
            self.assertIn("git", AGENTS[n].split(), n)

    def test_every_tool_a_file_runs_is_listed(self):
        for name, tools in list(SKILLS.items()) + list(AGENTS.items()):
            _, body = split(path_of(name).read_text())
            body = "\n".join(l for l in body.splitlines() if not l.startswith("**Prerequisites.**"))
            listed = {t.split(":")[0] for t in tools.split()}
            for tool, rx in USES.items():
                if rx.search(body):
                    self.assertIn(tool, listed, "%s runs %s but does not check it" % (name, tool))

    def test_listed_tools_are_registry_tools(self):
        for tools in list(SKILLS.values()) + list(AGENTS.values()):
            for t in tools.split():
                self.assertIn(t.split(":")[0], TOOLS)

    def test_registry_doc_names_the_users_of_each_tool(self):
        doc = (ROOT / "docs" / "prerequisites.md").read_text()
        for tool in ("gitleaks", "typos", "python3", "gh", "gh-auth", "gh-issues"):
            row = next(l for l in doc.splitlines() if l.startswith("| `%s` |" % tool))
            users = [n for n, t in list(SKILLS.items()) + list(AGENTS.items()) if tool in [x.split(":")[0] for x in t.split()]]
            for u in users:
                self.assertIn("`%s`" % u, row, "%s row does not name %s" % (tool, u))


class PocLogTests(unittest.TestCase):
    def setUp(self):
        self.fm, self.body = split(path_of("poc-log").read_text())

    def step(self, n):
        return next(l for l in self.body.splitlines() if l.startswith("%d. " % n))

    def test_time_check_runs_the_script(self):
        s = self.step(4)
        self.assertIn('run exactly `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/time_check.py" --root "<root>" --docs <docs>`', s)
        self.assertIn("Print its first line exactly as the script printed it, on a line of its own, and put any "
                      "comment on the next line, never inside it.", s)
        self.assertIn("If its second line is `timebox: over`, say so plainly", s)
        self.assertIn("print `Time check: not run (<reason>)` and nothing else about time: never work out elapsed "
                      "time or count entries yourself.", s)
        self.assertIn("Never write the time line or the reason into `<docs>/LOG.md`.", s)
        self.assertNotIn("compute elapsed", s)

    def test_append_with_edit_then_run_the_script_as_written(self):
        self.assertIn("append it to the end of `<docs>/LOG.md` with the Edit tool", self.step(3))
        s = self.step(4)
        self.assertIn("Otherwise, after the entry is in the file, run exactly", s)
        self.assertIn("as a command on its own: no `cd` in front, no extra flags, nothing joined to it (it takes the "
                      "root as an argument).", s)
        self.assertIn("if the prerequisites check skipped `python3`, do not run the script: print the checker's "
                      "`skipped:` line as it is, then `Time check: not run (python3 skipped)`.", s)

    def test_next_rule_keys_on_the_script(self):
        s = self.step(5)
        self.assertIn("First, if the time check printed `timebox: over` and the Decision is `none yet`, the line is "
                      "`Next: /spike-loop:poc-checkpoint <iterate | pivot | harden | stop | pause>` to decide now, "
                      "never `/spike-loop:poc-verify`.", s)

    def test_script_is_pre_approved(self):
        for rule in ['Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/time_check.py *)',
                     'Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/time_check.py" *)']:
            self.assertIn("  - " + rule, self.fm)


class TimeCheckSharedTests(unittest.TestCase):
    """#34: poc-checkpoint and poc-help run the script too, never estimate the time themselves."""

    def test_checkpoint_and_help_run_the_script(self):
        for name in ("poc-checkpoint", "poc-help"):
            fm, body = split(path_of(name).read_text())
            for rule in ['Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/time_check.py *)',
                         'Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/time_check.py" *)']:
                self.assertIn("  - " + rule, fm, name)
            self.assertIn('run exactly `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/time_check.py" --root "<root>" --docs <docs>`', body, name)
            self.assertIn("`Time check: not run (python3 skipped)`", body, name)
            self.assertNotIn("use `date` for the arithmetic", body, name)
            self.assertNotIn("elapsed wall-clock time", body, name)


class PocHelpReadOnlyTests(unittest.TestCase):
    """#31: allowed-tools only pre-approves; disallowed-tools removes the write tools."""

    def test_write_tools_are_removed(self):
        fm, _ = split(path_of("poc-help").read_text())
        listed = [l.strip()[2:] for l in fm[fm.index("disallowed-tools:") + 1:] if l.startswith("  - ")]
        for tool in ("Write", "Edit", "NotebookEdit"):
            self.assertIn(tool, listed)


class EnginesTests(unittest.TestCase):
    """#33: the manifest declares the minimum Claude Code version."""

    def test_minimum_version(self):
        import json
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
        self.assertEqual(manifest.get("engines"), {"claude-code": ">=2.1.325"})


class PocResearchTests(unittest.TestCase):
    def test_without_python_it_researches_public_sources(self):
        _, body = split(path_of("poc-research").read_text())
        step = next(l for l in body.splitlines() if l.startswith("1. "))
        self.assertIn("If the prerequisites check skipped `python3`, do not run it: treat the setup as not done and "
                      "research public sources only, saying so in one line.", step)

    def test_setup_check_runs_under_the_read_block(self):
        # #47: a `..` path cannot be checked against blockReadsOutsideWorkingDirectories and is refused.
        text = path_of("poc-research").read_text()
        fm, body = split(text)
        self.assertNotIn("${CLAUDE_SKILL_DIR}/..", text)
        cmd = 'python3 "${CLAUDE_PLUGIN_ROOT}/skills/poc-sources/scripts/spike_sources.py" status'
        step = next(l for l in body.splitlines() if l.startswith("1. "))
        self.assertIn("Run `%s` as a command on its own" % cmd, step)
        for rule in ["Bash(python3 ${CLAUDE_PLUGIN_ROOT}/skills/poc-sources/scripts/spike_sources.py status)",
                     "Bash(%s)" % cmd]:
            self.assertIn("  - " + rule, fm)

    def test_a_refused_setup_check_is_first_use(self):
        _, body = split(path_of("poc-research").read_text())
        step = next(l for l in body.splitlines() if l.startswith("1. "))
        self.assertIn("If the check cannot run (refused, not found, or it does not print the two lines), say so in one "
                      "line and treat it as first use: follow step 2 as if the agent is MISSING.", step)


class NoSiblingSkillPathsTests(unittest.TestCase):
    def test_no_skill_reaches_a_sibling_through_dotdot(self):
        # A path with `..` is refused under blockReadsOutsideWorkingDirectories (#47).
        for path in sorted((PLUGIN / "skills").glob("*/SKILL.md")):
            self.assertNotIn("${CLAUDE_SKILL_DIR}/..", path.read_text(), path.parent.name)


SHELL_RULE = ("**Shell calls.** Permissions judge a whole Bash call, and a command built on a shell variable or `$(...)` is refused "
              "before it runs, whatever is allowed. So send one command per Bash call, never joined to another with `;`, `&&`, `||` "
              "or `|`, except as `cd \"<root>\" && <command>`. Write paths out in full, never in a variable (`R=...`, `$TMPDIR`): run "
              "`mktemp -d` as a command on its own when you need a scratch directory and use the path it prints. Read, list and "
              "search files with Read, Glob and Grep, not `cat`, `head`, `tail`, `ls` or `grep`. Run the repo's check as "
              "`cd \"<root>\" && ./verify.sh`. If a call is refused, do not retry it in another form: finish the task with what you "
              "could read, and name in your report each command you could not run.")


class AgentShellCallsTests(unittest.TestCase):
    """#46: agents opened with compound and variable-built Bash calls, refused as a whole."""

    def test_every_agent_has_the_rule_after_paths(self):
        for path in sorted((PLUGIN / "agents").glob("*.md")):
            lines = path.read_text().splitlines()
            self.assertIn(SHELL_RULE, lines, path.name)
            i = next(n for n, l in enumerate(lines) if l.startswith("**Paths.**"))
            self.assertEqual(lines[i + 2], SHELL_RULE, path.name)

    def test_agents_with_a_tools_list_have_glob_and_grep(self):
        for path in sorted((PLUGIN / "agents").glob("*.md")):
            m = re.search(r"(?m)^tools: (.*)$", path.read_text())
            if m:
                tools = [t.strip() for t in m.group(1).split(",")]
                self.assertIn("Glob", tools, path.name)
                self.assertIn("Grep", tools, path.name)

    def test_no_agent_works_in_tmpdir_or_runs_bare_verify(self):
        for path in sorted((PLUGIN / "agents").glob("*.md")):
            body = path.read_text().replace(SHELL_RULE, "")
            self.assertNotIn("$TMPDIR", body, path.name)
            self.assertNotRegex(body, r"(?<!&& )`\./verify\.sh`", path.name)


SKILL_SHELL_RULE = ("**Shell calls.** Permissions judge a whole Bash call, and a command built on a shell variable or `$(...)` is r"
    "efused before it runs, whatever is allowed. So send one command per Bash call, never joined to another with `;"
    "`, `&&`, `||` or `|`, except as `cd \"<dir>\" && <command>` with the directory written out: run `date` and each "
    "git command as a call of its own. Write paths out in full, never in a variable (`R=...`, `$TMPDIR`). Read, lis"
    "t and search files with Read, Glob and Grep, not `cat`, `head`, `tail`, `ls` or `grep`, and write or append to"
    " a file with Write or Edit, never with `>`, `>>`, a heredoc or `tee`. If a call is refused, do not retry it in"
    " another form: carry on without it, and say in one line which command could not run.")


class SkillShellCallsTests(unittest.TestCase):
    """#19 runs: poc-checkpoint and poc-help sent `R=<root>; git ...`, `cd ... && date && git ...` and
    `cat >> LOG.md <<EOF`, refused as a whole. Every poc-* skill has the rule after Paths (Prerequisites
    in poc-sources, which has no Paths rule)."""

    def test_every_skill_has_the_rule_after_paths(self):
        for path in sorted((PLUGIN / "skills").glob("poc-*/SKILL.md")):
            lines = path.read_text().splitlines()
            self.assertIn(SKILL_SHELL_RULE, lines, path.parent.name)
            anchor = next((n for n, l in enumerate(lines) if l.startswith("**Paths.**")), None)
            if anchor is None:
                anchor = next(n for n, l in enumerate(lines) if l.startswith("**Prerequisites.**"))
            self.assertEqual(lines[anchor + 2], SKILL_SHELL_RULE, path.parent.name)

    def test_no_skill_step_writes_with_the_shell(self):
        for path in sorted((PLUGIN / "skills").glob("poc-*/SKILL.md")):
            body = path.read_text().replace(SKILL_SHELL_RULE, "")
            self.assertNotRegex(body, r"`[^`]*(>>|<<)[^`]*`", path.parent.name)
            self.assertNotIn("$TMPDIR", body, path.parent.name)


if __name__ == "__main__":
    unittest.main()
