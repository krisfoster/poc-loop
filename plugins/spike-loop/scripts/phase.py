#!/usr/bin/env python3
"""The phase guide of the issue-driven workflow (docs/async-workflow/orchestrators.md, section 3). Standard library,
Python 3.9+.

Usage: python3 phase.py --root <repo root> [--labels <file> | --gh-labels]

Prints exactly three lines and exits 0:
    phase: unstarted | shaping | shaped | designed | wired | reopened: <sections>
    next: <the command to run, with its arguments, or "queue" when the queue decides>
    because: <one sentence naming the marker that was or was not found>

The phase is the first marker missing, read top down: spec/PROJECT.md, its Shape agreed line, spec/DESIGN.md and its
status line, the Project rules version in spec/CONSTITUTION.md, the two dollar caps in spec/workflow.yml, the feature
issue template, and (only when asked) the state:refining label. A file that cannot be read or parsed counts as its
marker being absent and is named in the because line. The script writes nothing. It runs `gh` only with --gh-labels
(`gh label list --json name`); --labels takes that command's saved output, or one label name per line.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, Optional, Tuple

PROJECT = "spec/PROJECT.md"
DESIGN = "spec/DESIGN.md"
CONSTITUTION = "spec/CONSTITUTION.md"
WORKFLOW = "spec/workflow.yml"
TEMPLATE = ".github/ISSUE_TEMPLATE/feature.md"
STATE_LABEL = "state:refining"
CAPS = ("max_budget_usd_per_session", "max_budget_usd_per_feature")
REOPENED_RE = re.compile(r"^Design: proposed, not agreed \(reopened: (.+)\)\s*$")
VERSION_RE = re.compile(r"^Version:\s*(\d+)\.(\d+)\.(\d+)")

Reader = Callable[[str], Optional[str]]
Result = Tuple[str, str, str]


def file_reader(root: Path) -> Reader:
    def read(rel: str) -> Optional[str]:
        try:
            return (root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None
    return read


def design_status(text: str) -> str:
    """The status line: the first non-blank line after the title, else the first line that starts like one."""
    lines = text.splitlines()
    title = next((i for i, l in enumerate(lines) if l.startswith("# ")), None)
    if title is not None:
        for line in lines[title + 1:]:
            if line.strip():
                if line.startswith("Design agreed:") or line.startswith("Design: proposed, not agreed"):
                    return line.strip()
                break
    for line in lines:
        if line.startswith("Design agreed:") or line.startswith("Design: proposed, not agreed"):
            return line.strip()
    return ""


def rules_version(text: str) -> Optional[Tuple[int, int, int]]:
    """The version in the Project rules header; the first Version: line of the file when the section is not found."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if l.strip() == "## Project rules"), 0)
    for line in lines[start:]:
        m = VERSION_RE.match(line.strip())
        if m:
            return int(m.group(1)), int(m.group(2)), int(m.group(3))
    return None


def unset_caps(text: str) -> List[str]:
    values = {}
    for line in text.splitlines():
        if ":" in line and not line.lstrip().startswith("#") and not line.startswith((" ", "\t", "-")):
            key, _, value = line.partition(":")
            values[key.strip()] = value.split("#", 1)[0].strip()
    out = []
    for key in CAPS:
        try:
            float(values.get(key, ""))
        except ValueError:
            out.append(key)
    return out


def parse_labels(text: str) -> Optional[List[str]]:
    """Names from `gh label list --json name` output, a JSON list of names, or one name per line. None when unparsable."""
    stripped = text.strip()
    if not stripped:
        return []
    if stripped.startswith("{"):
        return None
    if stripped.startswith("["):
        try:
            data = json.loads(stripped)
        except ValueError:
            return None
        if not isinstance(data, list):
            return None
        names = []
        for item in data:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                names.append(item["name"])
            elif isinstance(item, str):
                names.append(item)
            else:
                return None
        return names
    return [l.strip() for l in stripped.splitlines() if l.strip()]


def evaluate(read: Reader, labels: Optional[List[str]] = None, labels_note: str = "") -> Result:
    """(phase, next, because). `labels` is None when the labels were not checked; `labels_note` says why."""
    project = read(PROJECT)
    if project is None:
        return "unstarted", "/spike-loop:project", "%s is missing" % PROJECT
    if any(l.startswith("Shape: proposed, not agreed") for l in project.splitlines()):
        return "shaping", "/spike-loop:project continue the Shape", "%s says Shape: proposed, not agreed" % PROJECT
    if not any(l.startswith("Shape agreed:") for l in project.splitlines()):
        return "shaping", "/spike-loop:project continue the Shape", "%s has no Shape agreed line" % PROJECT
    design = read(DESIGN)
    if design is None:
        return "shaped", "/spike-loop:design", "%s is missing" % DESIGN
    status = design_status(design)
    m = REOPENED_RE.match(status)
    if m:
        return "reopened: %s" % m.group(1).strip(), "/spike-loop:design", "%s says %s" % (DESIGN, status)
    if not status.startswith("Design agreed:"):
        return "shaped", "/spike-loop:design", "%s says %s" % (DESIGN, status or "nothing: it has no status line")
    constitution = read(CONSTITUTION)
    if constitution is None:
        return "designed", "/spike-loop:design", "%s is missing" % CONSTITUTION
    version = rules_version(constitution)
    if version is None:
        return "designed", "/spike-loop:design", "the Project rules in %s have no Version line" % CONSTITUTION
    if version < (1, 0, 0):
        return ("designed", "/spike-loop:design", "the Project rules in %s are at version %d.%d.%d; design agrees them into 1.0.0"
                % ((CONSTITUTION,) + version))
    workflow = read(WORKFLOW)
    if workflow is None:
        return "designed", "/spike-loop:setup", "%s is missing" % WORKFLOW
    unset = unset_caps(workflow)
    if unset:
        return "designed", "/spike-loop:setup", "%s is unset in %s" % (" and ".join(unset), WORKFLOW)
    if read(TEMPLATE) is None:
        return "designed", "/spike-loop:setup", "%s is missing" % TEMPLATE
    if labels is not None and STATE_LABEL not in labels:
        return "designed", "/spike-loop:setup", "the repository has no %s label" % STATE_LABEL
    checked = "the labels exist" if labels is not None else ("the labels were not checked%s" % (" (%s)" % labels_note if labels_note else ""))
    return "wired", "queue", "spec/ is agreed, the caps are set, the template exists and %s" % checked


def gh_labels(root: Path) -> Tuple[Optional[List[str]], str]:
    try:
        r = subprocess.run(["gh", "label", "list", "--json", "name", "--limit", "500"], capture_output=True, text=True,
                           timeout=60, cwd=str(root) if root.is_dir() else None)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "gh label list could not run: %s" % exc.__class__.__name__
    if r.returncode != 0:
        return None, "gh label list failed: %s" % (r.stderr.strip().splitlines() or ["exit %d" % r.returncode])[-1][:80]
    names = parse_labels(r.stdout)
    return (names, "") if names is not None else (None, "gh label list printed something that is not a label list")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="the phase of an issue-driven project")
    ap.add_argument("--root", required=True, help="the repository root")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--labels", help="a file holding `gh label list --json name` output, or one label name per line")
    group.add_argument("--gh-labels", action="store_true", help="run `gh label list --json name` in --root")
    a = ap.parse_args(argv)
    labels: Optional[List[str]] = None
    note = ""
    if a.labels:
        try:
            labels = parse_labels(Path(a.labels).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            labels = None
        if labels is None:
            note = "the labels file could not be read"
    elif a.gh_labels:
        labels, note = gh_labels(Path(a.root))
    phase, nxt, because = evaluate(file_reader(Path(a.root)), labels, note)
    print("phase: %s" % phase)
    print("next: %s" % nxt)
    print("because: %s" % because)
    return 0


if __name__ == "__main__":
    sys.exit(main())
