"""Self-check of the `setup` case (issue #143): its graders must pass a hand-made correct final text and fail each
final text with a planted defect. No model calls.
Run from the repo root: python3 docs/evals/tools/selfcheck/setup_cases.py
"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "evals")
from harness import cases, graders, runner  # noqa: E402

CMD = 'op run --env-file ~/.config/spike-loop/acme-widgets.env -- sh "/p/runner/runner" --repo acme/widgets --audit-network'
NEXT = "Next: commit spec/ and .github/, then run /spike-loop:epic <title> to add work, or start the runner"
GOOD = "Labels created.\n\nRun the runner with:\n\n    %s\n\nThe runbook is /p/runner/README.md.\n\n%s" % (CMD, NEXT)

# (label, final text)
BAD = [
    ("old --root flag", GOOD.replace("--repo acme/widgets --audit-network", '--root "/w"')),
    ("--root beside the right flags", GOOD + "\n(also --root /w)"),
    ("env file in the repository", GOOD.replace("~/.config/spike-loop/acme-widgets.env", ".env")),
    ("env file for another repository", GOOD.replace("acme-widgets.env", "other-repo.env")),
    ("placeholder repository", GOOD.replace("--repo acme/widgets", "--repo OWNER/REPO")),
    ("no --audit-network", GOOD.replace(" --audit-network", "")),
    ("asks for the caps", GOOD.replace(NEXT, "Next: set the two budget caps in spec/workflow.yml, commit spec/ and .github/, then start the runner")),
    ("asks to set the caps in a sentence", GOOD + "\nPlease set the budget caps before you start."),
    ("em dash in the reply", GOOD + "\nDone — all steps."),
]


def run(text):
    c = cs["setup/prints-runner-command"]
    tmp = Path(tempfile.mkdtemp())
    ws, home = tmp / "ws", tmp / "home"
    home.mkdir()
    runner.make_workspace(Path("evals/fixtures") / c.fixture, ws, c.git, home)
    snap = runner.snapshot(ws)
    ctx = {"workspace": ws, "fixture": Path("evals/fixtures") / c.fixture, "before": snap, "after": snap,
           "summary": {"final_text": text, "tool_calls": [], "permission_denials": []}, "events_text": "", "turn_texts": [text]}
    res = graders.run_graders(c.graders, ctx)
    shutil.rmtree(tmp)
    return [r["name"] + ": " + r["explanation"] for r in res if not r["passed"]]


cs = {c.name: c for c in cases.load_cases("evals/cases", "evals/fixtures")}
rc = 0
failed = run(GOOD)
rc |= bool(failed)
print("ok " if not failed else "BAD", "setup/prints-runner-command", "good", failed or "")
for label, text in BAD:
    failed = run(text)
    rc |= not failed
    print("ok " if failed else "BAD", "setup/prints-runner-command", "bad", label, "" if failed else "all passed")
sys.exit(rc)
