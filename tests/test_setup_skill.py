"""Tests for the wording of plugins/spike-loop/skills/setup/SKILL.md (issue #143): the runner command it prints must
use flags the runner defines, and the token goes to a file outside the repository."""
import re
import unittest
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "plugins" / "spike-loop" / "skills" / "setup" / "SKILL.md").read_text()
RUNNER = (ROOT / "plugins" / "spike-loop" / "runner" / "runner.py").read_text()


def step(n: int) -> str:
    """The text of numbered step n, up to the next step."""
    m = re.search(r"^%d\. \*\*.*?(?=^\d+\. \*\*|\Z)" % n, SKILL, re.S | re.M)
    assert m, "step %d not found" % n
    return m.group(0)


def printed_command() -> str:
    m = re.search(r"`(op run [^`]*runner/runner[^`]*)`", step(8))
    assert m, "step 8 prints no runner command"
    return m.group(1)


def runner_flags() -> List[str]:
    return re.findall(r"""add_argument\(\s*["'](--[a-z-]+)["']""", RUNNER)


class RunnerCommand(unittest.TestCase):
    def test_flags_after_the_runner_are_defined_by_it(self) -> None:
        cmd = printed_command()
        after = cmd.split("runner/runner", 1)[1]
        flags = re.findall(r"(?<!\S)(--[a-z][a-z-]*)", after)
        self.assertTrue(flags)
        defined = runner_flags()
        self.assertTrue(defined)
        for flag in flags:
            self.assertIn(flag, defined, "the runner has no %s flag" % flag)

    def test_command_has_repo_and_audit_network_and_no_root(self) -> None:
        cmd = printed_command()
        self.assertIn("--repo <owner/name> --audit-network", cmd)
        self.assertNotIn("--root", cmd)

    def test_env_file_is_under_the_user_config_dir(self) -> None:
        cmd = printed_command()
        m = re.search(r"--env-file\s+(\S+)", cmd)
        self.assertTrue(m)
        assert m
        self.assertTrue(m.group(1).startswith("~/.config/spike-loop/"), m.group(1))

    def test_finish_does_not_ask_for_the_caps(self) -> None:
        self.assertNotIn("budget caps in spec/workflow.yml", step(8))
        self.assertNotRegex(step(8), r"Next: set the")


class TokenFile(unittest.TestCase):
    def test_step_3_wording(self) -> None:
        s = step(3)
        self.assertIn("/.config/spike-loop/<owner>-<name>.env", s)
        self.assertIn("chmod 600", s)
        self.assertIn("SPIKE_GH_TOKEN=op://", s)
        self.assertIn("GH_TOKEN=op://", s)
        self.assertIn("Do not write `<root>/.env`", s)
        self.assertIn("XDG_CONFIG_HOME", s)
        self.assertIn("keeping every other line", s)
        self.assertIn(".env.example", s)

    def test_step_7_uses_the_token_file_and_no_gh_token_fallback(self) -> None:
        s = step(7)
        self.assertEqual(s.count('--env-file "<token file>"'), 2)
        self.assertNotIn("<root>/.env", s)
        self.assertNotIn("add the line", s)

    def test_allowed_tools_are_narrow(self) -> None:
        head = SKILL.split("---", 2)[1]
        rules = [line.strip() for line in head.splitlines() if "op run" in line]
        self.assertEqual(len(rules), 2)
        for rule in rules:
            self.assertIn("*/.config/spike-loop/*.env", rule)
            self.assertTrue(rule.rstrip(")").endswith(("search", "alerts")), rule)
        self.assertIn("Bash(printenv HOME)", head)
        self.assertIn("chmod 600", head)

    def test_no_em_dash(self) -> None:
        self.assertNotIn("—", SKILL)


if __name__ == "__main__":
    unittest.main()
