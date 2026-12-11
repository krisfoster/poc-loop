#!/usr/bin/env python3
"""The queue of the issue-driven workflow (docs/async-workflow/spec.md, section 9): which issue the runner works
on next, and the housekeeping before the pick.

  queue.py status --root <repo> [--config <workflow.yml>] [--log <runs.log>]
  queue.py next   --root <repo> [--config <workflow.yml>] [--log <runs.log>] [--repo owner/name]

`status` reads GitHub through scripts/gh_issue.py and prints the queue by state, each issue's age and claim, the
stale claims marked, and a last line `next: <skill> <n>`, `next: deps` or `next: idle`. It changes nothing.
`next` does the housekeeping first (stale claims released and blocked, closed-unmerged pull requests blocked,
feature budgets enforced, reset lines written) and then prints only the `next:` line. Standard library only; the
GitHub CLI must be signed in (or GH_TOKEN set) for whoever runs it.

runs.log holds one JSON object per line: {"kind": "run", "at": iso, "issue": n or null, "skill": s, "cost": usd or
null, "result": "Result: ..." or "", "ok": bool} and {"kind": "reset", "at": iso, "issue": n}.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import gh_issue  # noqa: E402
from spec_lint import read_config  # noqa: E402

PRIORITY = {"priority:critical": 0, "priority:high": 1, "priority:medium": 2, "priority:low": 3}
STATE_ORDER = {"state:needs-human": 0, "state:ready-to-implement": 1, "state:refining": 2, None: 3}
SKILL_FOR = {"state:needs-human": "refine", "state:ready-to-implement": "implement", "state:refining": "refine", None: "refine"}
MARKER = gh_issue.MARKER


def now() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(text: Optional[str]) -> Optional[datetime]:
    if not text:
        return None
    try:
        return datetime.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def hours_since(text: Optional[str]) -> Optional[float]:
    t = parse_time(text)
    return None if t is None else (now() - t).total_seconds() / 3600.0


def config_number(cfg: Dict[str, object], key: str, default: float) -> float:
    v = cfg.get(key)
    try:
        return float(str(v)) if v not in (None, "", "unset") else default
    except ValueError:
        return default


def read_log(path: Optional[str]) -> List[Dict[str, object]]:
    if not path or not os.path.isfile(path):
        return []
    out: List[Dict[str, object]] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                out.append(entry)
    return out


def append_log(path: Optional[str], entry: Dict[str, object]) -> None:
    if not path:
        return
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def spend_since_reset(log: Sequence[Dict[str, object]], issue: int, session_cap: float) -> float:
    total = 0.0
    for e in log:
        if e.get("issue") != issue:
            continue
        if e.get("kind") == "reset":
            total = 0.0
        elif e.get("kind") == "run":
            cost = e.get("cost")
            total += float(str(cost)) if isinstance(cost, (int, float)) else session_cap
    return total


def last_run(log: Sequence[Dict[str, object]], issue: int) -> Optional[Dict[str, object]]:
    for e in reversed(log):
        if e.get("issue") == issue and e.get("kind") in ("run", "reset"):
            return e
    return None


def last_deps_hours(log: Sequence[Dict[str, object]]) -> Optional[float]:
    for e in reversed(log):
        if e.get("kind") == "run" and e.get("skill") == "deps":
            h = hours_since(str(e.get("at")))
            return h
    return None


def comment(gh: gh_issue.Gh, number: int, text: str, dry: bool) -> None:
    if not dry:
        gh_issue.post_comment(gh, number, text)


def set_blocked(gh: gh_issue.Gh, number: int, why: str, dry: bool) -> None:
    if dry:
        return
    gh_issue.set_state(gh, number, "state:blocked")
    gh_issue.post_comment(gh, number, "Blocked by the runner: %s" % why)


def cleanup_merged(gh: gh_issue.Gh, closed: List[Dict[str, object]], dry: bool) -> List[str]:
    """Closed issues whose pull request merged lose `state:pr-open` and `in-progress`. A closed issue whose pull
    request is closed unmerged, open or not found is left alone: no block, no comment, no stale-claim check."""
    lines: List[str] = []
    for iss in closed:
        if iss.get("state_label") != "state:pr-open":
            continue
        n = int(str(iss["number"]))
        if gh_issue.pr_state(gh, n) != "merged":
            continue
        lines.append("pr merged: #%d" % n)
        if not dry:
            gh_issue.remove_label(gh, n, "state:pr-open")
            if iss.get("in_progress"):
                gh_issue.remove_label(gh, n, gh_issue.CLAIM)
        iss["state_label"] = None
        iss["in_progress"] = False
    return lines


def housekeeping(gh: gh_issue.Gh, issues: List[Dict[str, object]], cfg: Dict[str, object], log_path: Optional[str],
                 dry: bool) -> List[str]:
    """Stale claims, closed pull requests, resets and budgets. Returns one line per action (taken or, dry, found)."""
    lines: List[str] = []
    stale_hours = config_number(cfg, "stale_claim_hours", 24)
    session_cap = config_number(cfg, "max_budget_usd_per_session", 0)
    feature_cap = config_number(cfg, "max_budget_usd_per_feature", 0)
    log = read_log(log_path)
    for iss in issues:
        n = int(str(iss["number"]))
        state = iss.get("state_label")
        if iss.get("in_progress"):
            events = gh.api(gh.path("issues/%d/timeline?per_page=100" % n), headers=["Accept: application/vnd.github+json"])
            at = gh_issue.labeled_at(events if isinstance(events, list) else [], gh_issue.CLAIM)
            age = hours_since(at)
            if age is None or age > stale_hours:
                lines.append("stale: #%d claimed %s" % (n, "at an unknown time" if age is None else "%.1f hours ago" % age))
                if not dry:
                    gh_issue.remove_label(gh, n, gh_issue.CLAIM)
                    set_blocked(gh, n, "the in-progress claim from %s was older than %g hours with no result; the run "
                                       "that held it is gone. Check the branch, then set the state label to resume." % (at or "an unknown time", stale_hours), dry)
                iss["in_progress"] = False
                iss["state_label"] = "state:blocked"
                continue
        if state == "state:pr-open" and not iss.get("in_progress"):
            pr = gh_issue.pr_state(gh, n)
            if pr in ("closed", "none"):
                lines.append("pr %s: #%d" % (pr, n))
                set_blocked(gh, n, "its pull request was %s. Decide what to do with the branch, then set the state label to resume."
                            % ("closed without a merge" if pr == "closed" else "not found"), dry)
                iss["state_label"] = "state:blocked"
        last = last_run(log, n)
        if last and last.get("kind") == "run" and str(last.get("result", "")).endswith("state:blocked") \
                and iss.get("state_label") not in ("state:blocked", None) and not iss.get("in_progress"):
            lines.append("reset: #%d" % n)
            if not dry:
                append_log(log_path, {"kind": "reset", "at": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "issue": n})
                log = read_log(log_path)
        if feature_cap and iss.get("state_label") not in ("state:blocked", "state:pr-open") and not iss.get("in_progress"):
            spent = spend_since_reset(log, n, session_cap)
            if spent >= feature_cap:
                lines.append("budget: #%d spent %.2f USD of %.2f" % (n, spent, feature_cap))
                set_blocked(gh, n, "its feature budget is spent (%.2f USD of %.2f since the last reset). Raise the cap or "
                                   "set the state label to run again, which resets the sum." % (spent, feature_cap), dry)
                iss["state_label"] = "state:blocked"
    return lines


UNRECOGNISED = ("I did not read your latest comment as an answer, so nothing has run. Answer every numbered question "
                "(`1. <answer>`), or write `go with the defaults`. To answer one question at a time, run "
                "`/spike-loop:answer %d`.")


def candidates(gh: gh_issue.Gh, issues: List[Dict[str, object]], dry: bool) -> Tuple[List[Dict[str, object]], List[str]]:
    """Issues the runner may work, with the answered check for needs-human ones. Untrusted bodies are blocked."""
    out: List[Dict[str, object]] = []
    notes: List[str] = []
    for iss in issues:
        n = int(str(iss["number"]))
        state = iss.get("state_label")
        labels = [str(x) for x in iss.get("labels", [])]
        if iss.get("in_progress") or state in ("state:blocked", "state:pr-open") or "epic" in labels:
            continue
        if iss.get("open_blockers"):
            continue
        if state is None and iss.get("priority") is None:
            continue
        if state == "state:needs-human":
            try:
                data = gh_issue.read_issue(gh, n)
            except gh_issue.Untrusted as exc:
                notes.append("untrusted: #%d (%s)" % (n, exc))
                set_blocked(gh, n, "its body was written or edited by %s, who has no write permission on this repository. "
                                   "A maintainer checks the body, then sets the state label to resume." % exc, dry)
                continue
            if not data.get("answered"):
                if data.get("unrecognised"):
                    notes.append("unrecognised reply: #%d" % n)
                    if not dry:
                        gh_issue.post_comment(gh, n, UNRECOGNISED % n)
                continue
        out.append(iss)
    out.sort(key=lambda i: (PRIORITY.get(str(i.get("priority")), 4), STATE_ORDER.get(i.get("state_label"), 3),  # type: ignore[arg-type]
                            str(i.get("created_at") or ""), int(str(i["number"]))))
    return out, notes


def render_status(issues: List[Dict[str, object]], notes: List[str], pick: str) -> str:
    groups: Dict[str, List[str]] = {}
    for iss in issues:
        state = str(iss.get("state_label") or "untriaged")
        age = hours_since(str(iss.get("created_at") or ""))
        flags = []
        if iss.get("in_progress"):
            flags.append("in-progress")
        if iss.get("open_blockers"):
            flags.append("blocked by %s" % ", ".join("#%s" % b for b in iss["open_blockers"]))  # type: ignore[union-attr]
        line = "  #%s %s [%s] %s%s" % (iss["number"], iss.get("title"), iss.get("priority") or "no priority",
                                        "%.0fh old" % age if age is not None else "", (" (" + "; ".join(flags) + ")") if flags else "")
        groups.setdefault(state, []).append(line)
    lines = []
    for state in ["untriaged", "state:refining", "state:needs-human", "state:ready-to-implement", "state:pr-open", "state:blocked"]:
        if state in groups:
            lines.append(state + ":")
            lines.extend(groups[state])
    lines.extend(notes)
    lines.append(pick)
    return "\n".join(lines)


def decide(cfg: Dict[str, object], log_path: Optional[str], picked: List[Dict[str, object]]) -> str:
    if picked:
        first = picked[0]
        return "next: %s %s" % (SKILL_FOR.get(first.get("state_label"), "refine"), first["number"])  # type: ignore[arg-type]
    interval = config_number(cfg, "deps_interval_hours", 24)
    h = last_deps_hours(read_log(log_path))
    if interval > 0 and (h is None or h >= interval):
        return "next: deps"
    return "next: idle"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="the workflow queue")
    ap.add_argument("mode", choices=["status", "next"])
    ap.add_argument("--root", required=True, help="the repository checkout (for spec/workflow.yml when --config is not given)")
    ap.add_argument("--config", help="the workflow.yml to read caps from (the runner's copy from the default branch)")
    ap.add_argument("--log", help="the runner's runs.log")
    ap.add_argument("--repo", help="owner/name")
    a = ap.parse_args(argv)
    cfg_path = a.config or os.path.join(a.root, "spec", "workflow.yml")
    try:
        cfg = read_config(cfg_path) if os.path.isfile(cfg_path) else {}
    except (OSError, ValueError) as exc:
        print("queue: could not read %s (%s)" % (cfg_path, exc))
        return 1
    gh = gh_issue.Gh(a.repo)
    dry = a.mode == "status"
    try:
        issues = gh_issue.search(gh, [], False, None, True)
        closed = gh_issue.search_closed(gh)
        notes = cleanup_merged(gh, closed, dry) + housekeeping(gh, issues, cfg, a.log, dry)
        picked, more = candidates(gh, issues, dry)
        pick = decide(cfg, a.log, picked)
    except gh_issue.GhError as exc:
        print("queue: %s" % exc)
        return 1
    if dry:
        print(render_status(issues, notes + more, pick))
    else:
        for line in notes + more:
            print(line)
        print(pick)
    return 0


if __name__ == "__main__":
    sys.exit(main())
