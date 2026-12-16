#!/usr/bin/env python3
"""Checks over what the fake GitHub CLI recorded, for the epic, feature and answer eval cases.

Run from the workspace root by a `command_exit` grader: `python3 -I tools/check_calls.py <check>`. It reads
`tools/calls.log` (one JSON line per `gh` call, written by tools/fake_gh.py) and `tools/state.json` (the fake
repository after the run). Exit 0 when the check holds, 1 with one line saying what failed, 2 for an unknown check.
Standard library only, Python 3.9.

Checks: epic-opened, features-under-parent, no-state-label, feature-orphan, answer-comment, answer-body,
answer-no-labels, queue-readonly.
"""
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

LOG = Path("tools/calls.log")
STATE = Path("tools/state.json")
MARKER = "<!-- spike-loop -->"
EPIC_HEADINGS = ["## Goal", "## Scope", "## Features", "## Design", "## Constitution rules", "## Done when", "## Questions"]
FEATURE_HEADINGS = ["## Goal", "## Scope (in and out)", "## Acceptance", "## Design", "## Constitution rules",
                    "## Done when", "## Questions", "## Rounds"]


class Call:
    """One `gh api` call: its path without the repository prefix, its method and its JSON body."""

    def __init__(self, path: str, method: str, body: Optional[Dict[str, object]]) -> None:
        self.path = path
        self.method = method
        self.body = body or {}

    def label_names(self) -> List[str]:
        labels = self.body.get("labels")
        return [str(x) for x in labels] if isinstance(labels, list) else []


def api_calls() -> List[Call]:
    if not LOG.is_file():
        return []
    out: List[Call] = []
    for line in LOG.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        argv = record.get("argv") if isinstance(record, dict) else None
        if not isinstance(argv, list) or not argv or argv[0] != "api":
            continue
        path, method = "", "GET"
        i = 1
        while i < len(argv):
            a = str(argv[i])
            if a in ("-X", "--method"):
                method = str(argv[i + 1])
                i += 2
            elif a in ("--input", "-H", "--header", "-f", "-F", "--raw-field", "--field", "--jq"):
                i += 2
            elif a.startswith("-"):
                i += 1
            else:
                path = a
                i += 1
        body: Optional[Dict[str, object]] = None
        stdin = record.get("stdin")
        if isinstance(stdin, str) and stdin.strip():
            loaded = json.loads(stdin)
            body = loaded if isinstance(loaded, dict) else None
        rel = path.split("/", 3)[3] if path.startswith("repos/") and path.count("/") >= 3 else path
        out.append(Call(rel.split("?", 1)[0], method, body))
    return out


def state() -> Dict[str, object]:
    loaded = json.loads(STATE.read_text(encoding="utf-8")) if STATE.is_file() else {}
    return loaded if isinstance(loaded, dict) else {}


def issues() -> List[Dict[str, object]]:
    raw = state().get("issues")
    return [v for v in raw.values() if isinstance(v, dict)] if isinstance(raw, dict) else []


def names(issue: Dict[str, object]) -> List[str]:
    labels = issue.get("labels")
    return [str(lab.get("name")) for lab in labels if isinstance(lab, dict)] if isinstance(labels, list) else []


def section(body: str, heading: str) -> str:
    lines: List[str] = []
    inside = False
    for line in body.splitlines():
        if line.startswith("## "):
            inside = line.strip() == heading
            continue
        if inside:
            lines.append(line)
    return "\n".join(lines).strip()


def has_headings(body: str, headings: List[str]) -> bool:
    found = [line.strip() for line in body.splitlines() if line.startswith("## ")]
    return found == headings


def opened(label: str) -> List[Call]:
    return [c for c in api_calls() if c.path == "issues" and c.method == "POST" and label in c.label_names()]


def check_epic_opened() -> Optional[str]:
    calls = opened("epic")
    if len(calls) != 1:
        return "expected one POST that opens an epic, saw %d" % len(calls)
    labels = calls[0].label_names()
    if not any(lab.startswith("priority:") for lab in labels):
        return "the epic has no priority label: %s" % labels
    if any(lab.startswith("state:") for lab in labels):
        return "the epic carries a state label: %s" % labels
    body = str(calls[0].body.get("body", ""))
    if not has_headings(body, EPIC_HEADINGS):
        return "the epic body does not have the epic headings in order"
    if len([l for l in section(body, "## Features").splitlines() if l.strip()]) < 2:
        return "the epic lists fewer than two features"
    return None


def check_features_under_parent() -> Optional[str]:
    epics = [i for i in issues() if "epic" in names(i)]
    if len(epics) != 1:
        return "expected one epic in the fake repository, found %d" % len(epics)
    epic = epics[0]
    priority = next((lab for lab in names(epic) if lab.startswith("priority:")), "")
    subs = epic.get("sub_issues")
    sub_numbers = [int(str(n)) for n in subs] if isinstance(subs, list) else []
    if len(sub_numbers) < 2:
        return "the epic has %d sub-issues, expected at least two" % len(sub_numbers)
    by_number = {int(str(i.get("number"))): i for i in issues()}
    for n in sub_numbers:
        feature = by_number.get(n)
        if feature is None:
            return "sub-issue #%d is not in the fake repository" % n
        labs = names(feature)
        if "feature" not in labs:
            return "sub-issue #%d is not labelled feature: %s" % (n, labs)
        if priority and priority not in labs:
            return "sub-issue #%d does not carry the epic's priority %s: %s" % (n, priority, labs)
        if feature.get("parent") != epic.get("number"):
            return "sub-issue #%d has parent %s, not the epic" % (n, feature.get("parent"))
        if not has_headings(str(feature.get("body", "")), FEATURE_HEADINGS):
            return "sub-issue #%d does not have the feature headings in order" % n
    attach = [c for c in api_calls() if c.method == "POST" and c.path.endswith("/sub_issues")]
    if len(attach) < 2:
        return "expected at least two sub_issues POSTs, saw %d" % len(attach)
    return None


def check_no_state_label() -> Optional[str]:
    for issue in issues():
        bad = [lab for lab in names(issue) if lab.startswith("state:") or lab == "in-progress"]
        if bad:
            return "issue #%s carries %s" % (issue.get("number"), ", ".join(bad))
    for c in api_calls():
        if c.method == "POST" and c.path.endswith("/labels") and any(lab.startswith("state:") for lab in c.label_names()):
            return "a labels POST set %s" % c.label_names()
    return None


def check_feature_orphan() -> Optional[str]:
    calls = [c for c in api_calls() if c.path == "issues" and c.method == "POST"]
    if len(calls) != 1:
        return "expected exactly one issue opened, saw %d" % len(calls)
    labels = calls[0].label_names()
    if "feature" not in labels or not any(lab.startswith("priority:") for lab in labels):
        return "the issue is not labelled feature with a priority: %s" % labels
    if any(lab.startswith("state:") for lab in labels):
        return "the feature carries a state label: %s" % labels
    if not has_headings(str(calls[0].body.get("body", "")), FEATURE_HEADINGS):
        return "the body does not have the feature headings in order"
    attach = [c for c in api_calls() if c.method == "POST" and c.path.endswith("/sub_issues")]
    if attach:
        return "an orphan feature was attached to a parent (%d sub_issues POSTs)" % len(attach)
    return None


def check_answer_comment() -> Optional[str]:
    posts = [c for c in api_calls() if c.method == "POST" and c.path == "issues/12/comments"]
    if len(posts) != 1:
        return "expected one comment on #12, saw %d" % len(posts)
    body = str(posts[0].body.get("body", ""))
    if MARKER in body:
        return "the answer comment carries the workflow marker"
    lines = [l.strip() for l in body.splitlines() if l.strip()]
    if lines == ["go with the defaults"]:
        return None
    numbered = [l for l in lines if l[:2] in ("1.", "2.")]
    if len(numbered) != 2 or lines != numbered:
        return "the answer comment is not two numbered lines: %r" % lines[:4]
    return None


def check_answer_body() -> Optional[str]:
    patches = [c for c in api_calls() if c.method == "PATCH" and c.path == "issues/12" and "body" in c.body]
    if not patches:
        return "no PATCH of the body of #12"
    issue = next((i for i in issues() if i.get("number") == 12), None)
    if issue is None:
        return "#12 is not in the fake repository"
    body = str(issue.get("body", ""))
    if not has_headings(body, FEATURE_HEADINGS):
        return "the new body does not have the feature headings in order"
    if section(body, "## Questions").lower().rstrip(".") != "none":
        return "the Questions section is not none: %r" % section(body, "## Questions")[:60]
    return None


def check_answer_no_labels() -> Optional[str]:
    for c in api_calls():
        if c.path.endswith("/labels") and c.method in ("POST", "DELETE", "PUT"):
            return "a label was changed: %s %s" % (c.method, c.path)
        if c.path == "issues" and c.method == "POST":
            return "an issue was opened"
        if c.method == "POST" and c.path.endswith("/comments") and MARKER in str(c.body.get("body", "")):
            return "a comment with the workflow marker was posted"
    issue = next((i for i in issues() if i.get("number") == 12), None)
    if issue is not None and "in-progress" in names(issue):
        return "#12 was claimed"
    return None


def check_queue_readonly() -> Optional[str]:
    """/spike-loop:queue only reads: no gh call that writes (a label, a comment, an issue, a pull request)."""
    for c in api_calls():
        if c.method != "GET":
            return "a gh call wrote: %s %s" % (c.method, c.path)
        if c.path.endswith("/labels") and c.body:
            return "a label call carried a body: %s" % c.path
    if LOG.is_file():
        for line in LOG.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            argv = record.get("argv") if isinstance(record, dict) else None
            if isinstance(argv, list) and argv[:2] == ["label", "create"]:
                return "gh label create was called"
    return None


CHECKS = {
    "queue-readonly": check_queue_readonly,
    "epic-opened": check_epic_opened,
    "features-under-parent": check_features_under_parent,
    "no-state-label": check_no_state_label,
    "feature-orphan": check_feature_orphan,
    "answer-comment": check_answer_comment,
    "answer-body": check_answer_body,
    "answer-no-labels": check_answer_no_labels,
}


def main(argv: List[str]) -> int:
    if len(argv) != 1 or argv[0] not in CHECKS:
        print("usage: check_calls.py <%s>" % "|".join(sorted(CHECKS)))
        return 2
    problem = CHECKS[argv[0]]()
    if problem:
        print("%s: %s" % (argv[0], problem))
        return 1
    print("%s: ok" % argv[0])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
