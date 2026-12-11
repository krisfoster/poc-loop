"""The one-runner limit of the claim, checked on tests/fake_gh.py (decision D18, Risk 1 of the design).

`claim` in plugins/spike-loop/scripts/gh_issue.py reads the labels, then writes the `in-progress` label and a
"Claimed by" comment. It is not atomic, so one runner per repository is the supported rule. These cases show what
a second claim does: a claim made after another reports `lost` and writes nothing; two claims that both read the
labels before either writes both report `claimed` (the documented limit). No threads and no sleeps: the
interleaving is a stale label snapshot handed to the second claim.
Run: python3 -m unittest tests.test_claim_race
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FAKE_GH = HERE / "fake_gh.py"
sys.path.insert(0, str(ROOT / "plugins" / "spike-loop" / "scripts"))
import gh_issue  # noqa: E402

NUMBER = 7


class FakeGh(gh_issue.Gh):
    """The real Gh, with `gh` replaced by tests/fake_gh.py on the state file."""

    def __init__(self, state_file):
        super().__init__("octo/demo")
        self.env = dict(os.environ, FAKE_GH_STATE=str(state_file))

    def run(self, args, stdin=None):
        r = subprocess.run([sys.executable, str(FAKE_GH)] + list(args), input=stdin, capture_output=True, text=True,
                           env=self.env, timeout=60)
        if r.returncode != 0:
            raise gh_issue.GhError("fake gh failed: %s" % (r.stderr or r.stdout).strip())
        return r.stdout


class StaleReadGh(FakeGh):
    """Answers the label read of `claim` from a snapshot taken earlier, as if both claimants read before a write."""

    def __init__(self, state_file, snapshot):
        super().__init__(state_file)
        self.snapshot = snapshot

    def api(self, path, method="GET", body=None, headers=()):
        if method == "GET" and path.endswith("issues/%d/labels?per_page=100" % NUMBER):
            return self.snapshot
        return super().api(path, method, body, headers)


class ClaimRaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.state_file = self.tmp / "state.json"
        issue = {"number": NUMBER, "id": NUMBER * 10, "title": "A feature", "body": "", "state": "open",
                 "user": {"login": "kris"}, "labels": [{"name": "feature"}], "assignees": [], "comments": [],
                 "events": [], "sub_issues": [], "parent": None, "blocked_by": [], "editors": []}
        self.state_file.write_text(json.dumps({"repo": "octo/demo", "user": {"login": "kris"},
                                               "issues": {str(NUMBER): issue}}))

    def tearDown(self):
        shutil.rmtree(str(self.tmp))

    def issue(self):
        return json.loads(self.state_file.read_text())["issues"][str(NUMBER)]

    def claim_labels(self):
        return [lab["name"] for lab in self.issue()["labels"] if lab["name"] == gh_issue.CLAIM]

    def claim_comments(self):
        return [c for c in self.issue()["comments"] if "Claimed by" in c["body"]]

    def test_a_later_claim_loses_and_writes_nothing(self):
        gh = FakeGh(self.state_file)
        self.assertTrue(gh_issue.claim(gh, NUMBER, "runner-a"))
        events = list(self.issue()["events"])
        self.assertEqual(len(self.claim_comments()), 1)

        self.assertFalse(gh_issue.claim(gh, NUMBER, "runner-b"))

        self.assertEqual(self.claim_labels(), [gh_issue.CLAIM])
        self.assertEqual(len(self.claim_comments()), 1)
        self.assertIn("runner-a", self.claim_comments()[0]["body"])
        self.assertEqual(self.issue()["events"], events)

    def test_d18_two_claims_that_read_before_either_writes_both_win(self):
        # D18: the claim is read-then-write, not atomic. If this test fails because the second claim now reports
        # `lost`, the claim has become atomic: change this test, and the one-runner limit in the runner README.
        snapshot = FakeGh(self.state_file).api(FakeGh(self.state_file).path("issues/%d/labels" % NUMBER))
        self.assertNotIn(gh_issue.CLAIM, [lab["name"] for lab in snapshot])
        first = gh_issue.claim(StaleReadGh(self.state_file, snapshot), NUMBER, "runner-a")
        second = gh_issue.claim(StaleReadGh(self.state_file, snapshot), NUMBER, "runner-b")

        self.assertTrue(first)
        self.assertTrue(second)
        self.assertEqual(self.claim_labels(), [gh_issue.CLAIM])
        self.assertEqual(len(self.claim_comments()), 2)

    def test_a_live_read_makes_the_same_two_claims_claimed_then_lost(self):
        self.assertTrue(gh_issue.claim(FakeGh(self.state_file), NUMBER, "runner-a"))
        self.assertFalse(gh_issue.claim(FakeGh(self.state_file), NUMBER, "runner-b"))
        self.assertEqual(len(self.claim_comments()), 1)


if __name__ == "__main__":
    unittest.main()
