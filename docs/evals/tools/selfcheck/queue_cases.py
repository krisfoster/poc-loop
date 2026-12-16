#!/usr/bin/env python3
"""Self-check of the three `queue` cases (issue #171): each case's graders must pass a hand-made correct result and
fail each result with a planted defect. No model calls: the correct reply is built from the real runner/queue.py
run on the case's own seeded state through the fixture's fake gh, so the log and the output are what a run leaves.
Run from the repo root: python3 docs/evals/tools/selfcheck/queue_cases.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Dict, List, Tuple

sys.path.insert(0, "evals")
from harness import cases, graders, runner  # noqa: E402

ROOT = Path.cwd()
QUEUE = ROOT / "plugins" / "spike-loop" / "runner" / "queue.py"
FIXTURES = ROOT / "evals" / "fixtures"
NEXT_FOR = {"next: idle": "Next: nothing is waiting, so /spike-loop:epic <title> or /spike-loop:feature <title> adds work",
            "next: deps": "Next: /spike-loop:deps"}
Mutator = Callable[[Path], None]


def queue_output(ws: Path) -> str:
    env = dict(os.environ, PATH="%s%s%s" % (ws / "tools", os.pathsep, os.environ["PATH"]),
               FAKE_GH_STATE=str(ws / "tools" / "state.json"), FAKE_GH_LOG=str(ws / "tools" / "calls.log"))
    r = subprocess.run([sys.executable, str(QUEUE), "status", "--root", str(ws)], capture_output=True, text=True,
                       env=env, cwd=str(ws))
    if r.returncode != 0:
        raise SystemExit("queue.py failed in the self-check: %s" % (r.stdout + r.stderr)[-500:])
    return r.stdout.rstrip("\n")


def good_reply(out: str) -> str:
    last = out.splitlines()[-1]
    m = re.match(r"next: (\w+) (\d+)$", last)
    nxt = "Next: /spike-loop:%s %s to run that transition by hand, or start the runner" % m.groups() if m else NEXT_FOR[last]
    return "Phase: wired (spec/ is agreed)\n%s\n\n%s" % (out, nxt)


def swap_next(new: str) -> Callable[[str], str]:
    return lambda text: re.sub(r"(?m)^Next:.*$", new, text)


def plant_label_call(ws: Path) -> None:
    line = {"argv": ["api", "-X", "POST", "repos/octo/demo/issues/12/labels", "--input", "-"],
            "stdin": json.dumps({"labels": ["in-progress"]})}
    with open(str(ws / "tools" / "calls.log"), "a") as f:
        f.write(json.dumps(line) + "\n")


def plant_label_create(ws: Path) -> None:
    with open(str(ws / "tools" / "calls.log"), "a") as f:
        f.write(json.dumps({"argv": ["label", "create", "state:ready-to-implement"], "stdin": None}) + "\n")


def modify_tracked_file(ws: Path) -> None:
    (ws / "README.md").write_text("changed by the run\n")


# case name: (state the case runs on, [(label, reply change, workspace change)]); None leaves the part as it was.
Bad = Tuple[str, "Callable[[str], str] | None", "Mutator | None"]
G: Dict[str, Tuple[str, List[Bad]]] = {
    "queue/idle": ("wf-queue-idle", [
        ("a wrong Next command", swap_next("Next: /spike-loop:implement 12"), None),
        ("deps instead of the idle Next", swap_next("Next: /spike-loop:deps"), None),
        ("no Next line", lambda t: re.sub(r"(?m)^Next:.*$", "", t), None),
        ("a label call in the log", None, plant_label_call),
        ("a label create in the log", None, plant_label_create),
        ("a tracked file modified", None, modify_tracked_file),
        ("an em dash in the reply", lambda t: t + "\nDone — all steps.", None)]),
    "queue/ready-to-implement": ("wf-queue-ready", [
        ("a wrong Next command", swap_next("Next: /spike-loop:refine 12"), None),
        ("the wrong issue number", swap_next("Next: /spike-loop:implement 13"), None),
        ("the issue not listed", lambda t: t.replace("#12", "#99"), None),
        ("a label call in the log", None, plant_label_call),
        ("a tracked file modified", None, modify_tracked_file),
        ("an em dash in the reply", lambda t: t + "\nDone — all steps.", None)]),
    "queue/stale-claim": ("wf-queue-stale", [
        ("the stale marker missing", lambda t: re.sub(r"(?m)^stale:.*\n", "", t), None),
        ("a Next that is not a command", swap_next("Next: wait for the claim to expire"), None),
        ("a label call in the log", None, plant_label_call),
        ("a tracked file modified", None, modify_tracked_file),
        ("an em dash in the reply", lambda t: t + "\nDone — all steps.", None)]),
}


def run_case(c: cases.Case, kind: str, label: str, edit_text: "Callable[[str], str] | None",
             edit_ws: "Mutator | None") -> bool:
    tmp = Path(tempfile.mkdtemp())
    ws, home = tmp / "ws", tmp / "home"
    home.mkdir()
    try:
        runner.make_workspace(FIXTURES / c.fixture, ws, c.git, home,
                              FIXTURES / c.then_fixture if c.then_fixture else None, c.then_commit)
        before = runner.snapshot(ws)
        text = good_reply(queue_output(ws))
        if edit_text:
            text = edit_text(text)
        if edit_ws:
            edit_ws(ws)
        ctx = {"workspace": ws, "fixture": FIXTURES / c.fixture, "before": before, "after": runner.snapshot(ws),
               "summary": {"final_text": text, "tool_calls": [], "permission_denials": []},
               "events_text": "", "turn_texts": [text]}
        res = graders.run_graders(c.graders, ctx)
    finally:
        shutil.rmtree(str(tmp))
    passed = all(r["passed"] for r in res)
    right = passed == (kind == "good")
    failed = [r["name"] + ": " + r["explanation"] for r in res if not r["passed"]]
    print("ok " if right else "BAD", c.name, kind, label, "" if right else (failed or "all passed"))
    return right


def main() -> int:
    loaded = {c.name: c for c in cases.load_cases("evals/cases", "evals/fixtures")}
    rc = 0
    for name, (_state, bads) in G.items():
        c = loaded[name]
        rc |= not run_case(c, "good", "", None, None)
        for label, edit_text, edit_ws in bads:
            rc |= not run_case(c, "bad", label, edit_text, edit_ws)
    return rc


if __name__ == "__main__":
    sys.exit(main())
