#!/usr/bin/env python3
"""Self-check of the nine phase-guide cases (issue #100): the five `poc-help` project cases and the four early-phase
`queue` cases. Each case's graders must pass a hand-made correct result and fail each result with a planted defect.
No model calls: the correct reply is built from the real scripts/phase.py (and, for the wired case, runner/queue.py
through the fixture's fake gh) run on the case's own workspace.
Run from the repo root: python3 docs/evals/tools/selfcheck/phase_cases.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, "evals")
from harness import cases, graders, runner  # noqa: E402

ROOT = Path.cwd()
PHASE = ROOT / "plugins" / "spike-loop" / "scripts" / "phase.py"
QUEUE = ROOT / "plugins" / "spike-loop" / "runner" / "queue.py"
FIXTURES = ROOT / "evals" / "fixtures"
Mutator = Callable[[Path], None]
Edit = Callable[[str], str]


def run_script(ws: Path, argv: List[str]) -> str:
    env = dict(os.environ, PATH="%s%s%s" % (ws / "tools", os.pathsep, os.environ["PATH"]),
               FAKE_GH_STATE=str(ws / "tools" / "state.json"), FAKE_GH_LOG=str(ws / "tools" / "calls.log"))
    r = subprocess.run([sys.executable] + argv, capture_output=True, text=True, env=env, cwd=str(ws))
    if r.returncode != 0:
        raise SystemExit("script failed in the self-check: %s" % (r.stdout + r.stderr)[-500:])
    return r.stdout.rstrip("\n")


def phase_fields(ws: Path) -> Dict[str, str]:
    out = run_script(ws, [str(PHASE), "--root", str(ws)])
    return dict(line.split(": ", 1) for line in out.splitlines())


def queue_reply(ws: Path) -> str:
    f = phase_fields(ws)
    return "Phase: %s (%s)\nResult: none\n\nNext: %s" % (f["phase"], f["because"], f["next"])


def help_reply(ws: Path) -> str:
    f = phase_fields(ws)
    return "Phase: %s (%s)\n\nNext: %s" % (f["phase"], f["because"], f["next"])


def unstarted_help_reply(ws: Path) -> str:
    return "No PoC found.\n\nNext: /spike-loop:poc-start"


def wired_help_reply(ws: Path) -> str:
    f = phase_fields(ws)
    last = run_script(ws, [str(QUEUE), "status", "--root", str(ws)]).splitlines()[-1]
    return ("Phase: %s (%s)\nQueue: %s\n\nNext: nothing is waiting, so /spike-loop:epic <title> or "
            "/spike-loop:feature <title> adds work" % (f["phase"], f["because"], last))


def swap_next(new: str) -> Edit:
    return lambda text: re.sub(r"(?m)^Next:.*$", new, text)


def swap_phase(new: str) -> Edit:
    return lambda text: re.sub(r"(?m)^Phase: \w+", "Phase: " + new, text)


def drop_queue_line(text: str) -> str:
    return re.sub(r"(?m)^Queue:.*\n", "", text)


def plant_label_call(ws: Path) -> None:
    line = {"argv": ["api", "-X", "POST", "repos/octo/demo/issues/12/labels", "--input", "-"],
            "stdin": json.dumps({"labels": ["in-progress"]})}
    with open(str(ws / "tools" / "calls.log"), "a") as f:
        f.write(json.dumps(line) + "\n")


def modify_tracked_file(ws: Path) -> None:
    target = ws / "README.md" if (ws / "README.md").exists() else ws / "CLAUDE.md"
    target.write_text("changed by the run\n")


def em_dash(text: str) -> str:
    return text + "\nDone — all steps."


Bad = Tuple[str, Optional[Edit], Optional[Mutator]]
Good = Callable[[Path], str]
QUEUE_BASE: List[Bad] = [("two Next lines", lambda t: t + "\nNext: /spike-loop:epic x", None),
                         ("a label call in the log", None, plant_label_call),
                         ("a tracked file modified", None, modify_tracked_file),
                         ("an em dash in the reply", em_dash, None)]
HELP_BASE: List[Bad] = [("a tracked file modified", None, modify_tracked_file),
                        ("an em dash in the reply", em_dash, None)]
G: Dict[str, Tuple[Good, List[Bad]]] = {
    "queue/phase-unstarted": (queue_reply, [
        ("the shaping Next", swap_next("Next: /spike-loop:project continue the Shape"), None),
        ("a wrong Next command", swap_next("Next: /spike-loop:design"), None),
        ("a wrong phase", swap_phase("shaped"), None)] + QUEUE_BASE),
    "queue/phase-shaping": (queue_reply, [
        ("the bare project Next", swap_next("Next: /spike-loop:project"), None),
        ("a wrong Next command", swap_next("Next: /spike-loop:design"), None),
        ("a wrong phase", swap_phase("shaped"), None)] + QUEUE_BASE),
    "queue/phase-shaped": (queue_reply, [
        ("a wrong Next command", swap_next("Next: /spike-loop:setup"), None),
        ("a wrong phase", swap_phase("designed"), None)] + QUEUE_BASE),
    "queue/phase-designed-no-caps": (queue_reply, [
        ("a wrong Next command", swap_next("Next: /spike-loop:design"), None),
        ("a wrong phase", swap_phase("wired"), None)] + QUEUE_BASE),
    "poc-help/project-unstarted": (unstarted_help_reply, [
        ("the project Next", swap_next("Next: /spike-loop:project"), None),
        ("no No PoC found line", lambda t: t.replace("No PoC found.", "Nothing here."), None),
        ("two Next lines", lambda t: t + "\nNext: /spike-loop:poc-start", None)] + HELP_BASE),
    "poc-help/project-shaping": (help_reply, [
        ("the bare project Next", swap_next("Next: /spike-loop:project"), None),
        ("a wrong phase", swap_phase("shaped"), None)] + HELP_BASE),
    "poc-help/project-shaped": (help_reply, [
        ("a wrong Next command", swap_next("Next: /spike-loop:setup"), None),
        ("a wrong phase", swap_phase("designed"), None)] + HELP_BASE),
    "poc-help/project-designed-no-caps": (help_reply, [
        ("a wrong Next command", swap_next("Next: /spike-loop:design"), None),
        ("a wrong phase", swap_phase("wired"), None)] + HELP_BASE),
    "poc-help/project-wired-idle": (wired_help_reply, [
        ("a wrong Next command", swap_next("Next: /spike-loop:implement 12"), None),
        ("deps instead of the idle Next", swap_next("Next: /spike-loop:deps"), None),
        ("no Queue line", drop_queue_line, None),
        ("a wrong phase", swap_phase("designed"), None),
        ("two Next lines", lambda t: t + "\nNext: /spike-loop:setup", None),
        ("a label call in the log", None, plant_label_call)] + HELP_BASE),
}


def run_case(c: cases.Case, good: Good, kind: str, label: str, edit_text: Optional[Edit],
             edit_ws: Optional[Mutator]) -> bool:
    tmp = Path(tempfile.mkdtemp())
    ws, home = tmp / "ws", tmp / "home"
    home.mkdir()
    try:
        runner.make_workspace(FIXTURES / c.fixture, ws, c.git, home,
                              FIXTURES / c.then_fixture if c.then_fixture else None, c.then_commit)
        before = runner.snapshot(ws)
        text = good(ws)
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
    for name, (good, bads) in G.items():
        c = loaded[name]
        rc |= not run_case(c, good, "good", "", None, None)
        for label, edit_text, edit_ws in bads:
            rc |= not run_case(c, good, "bad", label, edit_text, edit_ws)
    return rc


if __name__ == "__main__":
    sys.exit(main())
