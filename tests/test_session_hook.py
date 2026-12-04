"""Tests for the SessionStart hook (#49): hooks/hooks.json and scripts/session_state.py.

The hook script carries a copy of the reference rules in docs/handoff/tools/check_git_rules.py, which
that script and docs/handoff/tools/mutate_git_rules.py test. These tests keep the copy identical,
keep the script self-contained, and run the offline hook check against the shipped script.

Run: python3 -m unittest discover -s tests
"""
import ast
import json
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PLUGIN = os.path.join(ROOT, "plugins", "spike-loop")
SCRIPT = os.path.join(PLUGIN, "scripts", "session_state.py")
REFERENCE = os.path.join(ROOT, "docs", "handoff", "tools", "check_git_rules.py")
HOOKS = os.path.join(PLUGIN, "hooks", "hooks.json")
CHECK = os.path.join(ROOT, "docs", "handoff", "tools", "check_session_state.py")
BLOCK = re.compile(r"^# ---- shared rules: begin\..*?^# ---- shared rules: end ----$", re.S | re.M)
STDLIB = {"argparse", "json", "os", "re", "subprocess", "sys"}


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class SharedRules(unittest.TestCase):
    def test_rules_block_is_identical_in_both_files(self):
        blocks = [BLOCK.findall(read(p)) for p in (REFERENCE, SCRIPT)]
        for path, found in zip((REFERENCE, SCRIPT), blocks):
            self.assertEqual(len(found), 1, "%s has one shared rules block" % path)
        self.assertEqual(blocks[1][0], blocks[0][0], "scripts/session_state.py and check_git_rules.py must hold the same rules")

    def test_block_holds_the_rules(self):
        block = BLOCK.findall(read(SCRIPT))[0]
        for name in ("EXCLUDE", "FIELDS", "def git(", "def gather(", "def parse_state(", "def stale_reasons("):
            self.assertIn(name, block)
        self.assertIn('"core.fsmonitor=false", "--no-optional-locks"', block)
        self.assertIn("def repo_programs(root):", block)
        self.assertIn("timeout=TIMEOUT", block)

    def test_script_is_self_contained(self):
        tree = ast.parse(read(SCRIPT))
        mods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                mods.add((node.module or "").split(".")[0])
        self.assertEqual(mods - STDLIB, set(), "the hook script imports only the standard library")
        self.assertNotIn("sys.path", read(SCRIPT))


class HooksFile(unittest.TestCase):
    def test_one_sessionstart_hook_with_a_short_timeout(self):
        hooks = json.loads(read(HOOKS))["hooks"]
        self.assertEqual(list(hooks), ["SessionStart"])
        self.assertEqual(len(hooks["SessionStart"]), 1)
        entry = hooks["SessionStart"][0]
        self.assertEqual(entry["matcher"], "startup|clear")
        self.assertEqual(len(entry["hooks"]), 1)
        h = entry["hooks"][0]
        self.assertEqual(h["type"], "command")
        self.assertEqual(h["timeout"], 5, "the default timeout is 600 s")
        self.assertEqual(h["command"], 'python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/session_state.py"')

    def test_script_prints_nothing_outside_a_poc(self):
        r = subprocess.run([sys.executable, "-I", SCRIPT, "--root", HERE], capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))


class OfflineHookCheck(unittest.TestCase):
    def test_check_session_state_passes(self):
        r = subprocess.run([sys.executable, CHECK, "--files", "2000"], capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:])


if __name__ == "__main__":
    unittest.main()
