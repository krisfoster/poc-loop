#!/usr/bin/env python3
"""The phase guide of the issue-driven workflow (docs/async-workflow/orchestrators.md, section 3). Standard library,
Python 3.9+.

Usage: python3 phase.py --root <repo root> [--labels <file> | --gh-labels]

Prints exactly three lines and exits 0:
    phase: unstarted | shaping | shaped | designed | wired | reopened: <sections>
    next: <the command to run, with its arguments, or "queue" when the queue decides>
    because: <one sentence naming the marker that was or was not found>

The phase is the first marker missing, read top down: spec/PROJECT.md and the status line under its `## Shape`
heading, spec/DESIGN.md and the status line after its title, the Version line of the `## Project rules` section of
spec/CONSTITUTION.md, the two dollar caps in spec/workflow.yml (read with the parser spec_lint, queue.py and the
runner use), the feature issue template, and (only when asked) the state:refining label. A reopened design
(`Design: proposed, not agreed (reopened: ...)`) is reported as the phase but does not stop the checks below it:
when they pass, `next:` is `queue`, because the queue keeps running while a person revises the design (D49). A file
that cannot be read or parsed counts as its marker being absent and is named in the because line. Marker lines
inside fenced code blocks are ignored. The script writes nothing. It runs `gh` only with --gh-labels
(`gh label list --search state:refining --json name`); --labels takes that command's saved output, or one label
name per line. A labels source that yields nothing usable means "not checked", never "the label is missing".
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Tuple, Union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spec_lint import parse_config  # noqa: E402

PROJECT = "spec/PROJECT.md"
DESIGN = "spec/DESIGN.md"
CONSTITUTION = "spec/CONSTITUTION.md"
WORKFLOW = "spec/workflow.yml"
TEMPLATE = ".github/ISSUE_TEMPLATE/feature.md"
STATE_LABEL = "state:refining"
CAPS = ("max_budget_usd_per_session", "max_budget_usd_per_feature")
REOPENED_RE = re.compile(r"^Design: proposed, not agreed \(reopened: (.+)\)\s*$")
VERSION_RE = re.compile(r"^Version:\s*(\d+)\.(\d+)\.(\d+)")
STATUS_PREFIXES = ("Design agreed:", "Design: proposed, not agreed")


class Unreadable:
    """A file that exists but cannot be read as UTF-8 text (R.5 G8)."""

    def __init__(self, reason: str) -> None:
        self.reason = reason


Text = Union[str, None, Unreadable]
Reader = Callable[[str], Text]
Result = Tuple[str, str, str]


def file_reader(root: Path) -> Reader:
    def read(rel: str) -> Text:
        path = root / rel
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except NotADirectoryError:
            return None
        except UnicodeDecodeError:
            return Unreadable("not UTF-8 text")
        except OSError as exc:
            return Unreadable(exc.__class__.__name__)
    return read


def unfenced(lines: Iterable[str]) -> Iterable[str]:
    """The lines outside ``` fences."""
    fenced = False
    for line in lines:
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if not fenced:
            yield line


def section(text: str, heading: str) -> Optional[List[str]]:
    """The unfenced lines under the exact `## <heading>` line, up to the next `## ` heading; None without the heading."""
    lines = list(unfenced(text.lstrip("﻿").splitlines()))
    start = next((i for i, l in enumerate(lines) if l.strip() == "## %s" % heading), None)
    if start is None:
        return None
    out: List[str] = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        out.append(line)
    return out


def shape_status(text: str) -> str:
    """The first non-blank line under `## Shape`, or an empty string."""
    lines = section(text, "Shape")
    if lines is None:
        return ""
    return next((l.strip() for l in lines if l.strip()), "")


def design_status(text: str) -> str:
    """The status line: the first non-blank line after the title, when it is one. Nothing else counts."""
    lines = text.lstrip("﻿").splitlines()
    title = next((i for i, l in enumerate(lines) if l.startswith("# ")), None)
    if title is None:
        return ""
    for line in lines[title + 1:]:
        if line.strip():
            return line.strip() if line.startswith(STATUS_PREFIXES) else ""
    return ""


def rules_version(text: str) -> Optional[Tuple[int, int, int]]:
    """The version on the first Version: line of the `## Project rules` section; None without the section or the line."""
    lines = section(text, "Project rules")
    if lines is None:
        return None
    for line in lines:
        m = VERSION_RE.match(line.strip())
        if m:
            return int(m.group(1)), int(m.group(2)), int(m.group(3))
    return None


def cap_problems(text: str) -> List[str]:
    """One phrase per cap that is not a finite number above zero, using the shared workflow.yml parser."""
    cfg = parse_config(text)
    unset: List[str] = []
    bad: List[str] = []
    for key in CAPS:
        raw = cfg.get(key)
        value = str(raw).strip() if isinstance(raw, str) else ""
        if not value or value == "unset":
            unset.append(key)
            continue
        try:
            number = float(value)
        except ValueError:
            bad.append("%s is not a number (%s)" % (key, value))
            continue
        if not math.isfinite(number) or number <= 0:
            bad.append("%s is not a positive number (%s)" % (key, value))
    out: List[str] = []
    if unset:
        out.append("%s %s unset" % (" and ".join(unset), "is" if len(unset) == 1 else "are"))
    out.extend(bad)
    return out


def parse_labels(text: str, json_only: bool = False) -> Optional[List[str]]:
    """Names from `gh label list --json name` output, a JSON list of names, or (unless json_only) one name per line.
    None when nothing usable is there: an empty text, JSON that is not a list of names, or no non-blank line."""
    stripped = text.strip().lstrip("﻿")
    if not stripped:
        return None
    if stripped.startswith("["):
        try:
            data = json.loads(stripped)
        except ValueError:
            return None
        names: List[str] = []
        for item in data if isinstance(data, list) else []:
            if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip():
                names.append(item["name"])
            elif isinstance(item, str) and item.strip():
                names.append(item)
            else:
                return None
        return names or None
    if json_only:
        return None
    try:
        json.loads(stripped)
        return None  # a JSON scalar or object (`null`, `true`, `{...}`) is not a list of names
    except ValueError:
        pass
    names = [l.strip() for l in stripped.splitlines() if l.strip()]
    return names or None


def evaluate(read: Reader, labels: Optional[List[str]] = None, labels_note: str = "") -> Result:
    """(phase, next, because). `labels` is None when the labels were not checked; `labels_note` says why."""
    reopened: Optional[str] = None

    def finish(phase: str, nxt: str, because: str) -> Result:
        if reopened is not None:
            return "reopened: %s" % reopened, nxt, "%s says reopened: %s; %s" % (DESIGN, reopened, because)
        return phase, nxt, because

    def absent(rel: str, value: Text) -> str:
        return "%s could not be read (%s)" % (rel, value.reason) if isinstance(value, Unreadable) else "%s is missing" % rel

    project = read(PROJECT)
    if not isinstance(project, str):
        return "unstarted", "/spike-loop:project", absent(PROJECT, project)
    shape = shape_status(project)
    if shape.startswith("Shape: proposed, not agreed"):
        return "shaping", "/spike-loop:project continue the Shape", "%s says Shape: proposed, not agreed" % PROJECT
    if not shape.startswith("Shape agreed:"):
        return "shaping", "/spike-loop:project continue the Shape", "%s has no Shape agreed line under ## Shape" % PROJECT
    design = read(DESIGN)
    if not isinstance(design, str):
        return "shaped", "/spike-loop:design", absent(DESIGN, design)
    status = design_status(design)
    m = REOPENED_RE.match(status)
    if m:
        reopened = m.group(1).strip()
    elif not status.startswith("Design agreed:"):
        return "shaped", "/spike-loop:design", "%s says %s" % (DESIGN, status or "nothing: the line after its title is not a status line")
    constitution = read(CONSTITUTION)
    if not isinstance(constitution, str):
        return finish("designed", "/spike-loop:design", absent(CONSTITUTION, constitution))
    version = rules_version(constitution)
    if version is None:
        return finish("designed", "/spike-loop:design", "the ## Project rules section of %s has no Version line" % CONSTITUTION)
    if version < (1, 0, 0):
        return finish("designed", "/spike-loop:design", "the Project rules in %s are at version %d.%d.%d; design agrees them into 1.0.0"
                      % ((CONSTITUTION,) + version))
    workflow = read(WORKFLOW)
    if not isinstance(workflow, str):
        return finish("designed", "/spike-loop:setup", absent(WORKFLOW, workflow))
    problems = cap_problems(workflow)
    if problems:
        return finish("designed", "/spike-loop:setup", "%s in %s" % ("; ".join(problems), WORKFLOW))
    template = read(TEMPLATE)
    if not isinstance(template, str):
        return finish("designed", "/spike-loop:setup", absent(TEMPLATE, template))
    if labels is not None and STATE_LABEL not in labels:
        return finish("designed", "/spike-loop:setup", "the repository has no %s label" % STATE_LABEL)
    checked = "the label exists" if labels is not None else ("the labels were not checked%s" % (" (%s)" % labels_note if labels_note else ""))
    return finish("wired", "queue", "spec/ is agreed, the caps are set, the template exists and %s" % checked)


def gh_labels(root: Path) -> Tuple[Optional[List[str]], str]:
    """The state label through `gh label list --search`, so the size of the label set does not matter (R.5 G9)."""
    try:
        r = subprocess.run(["gh", "label", "list", "--search", STATE_LABEL, "--json", "name", "--limit", "100"],
                           capture_output=True, text=True, timeout=60, cwd=str(root) if root.is_dir() else None)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "gh label list could not run: %s" % exc.__class__.__name__
    if r.returncode != 0:
        return None, "gh label list failed: %s" % (r.stderr.strip().splitlines() or ["exit %d" % r.returncode])[-1][:80]
    if r.stdout.strip() == "[]":
        return [], ""
    names = parse_labels(r.stdout, json_only=True)
    return (names, "") if names is not None else (None, "gh label list printed something that is not a label list")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="the phase of an issue-driven project")
    ap.add_argument("--root", required=True, help="the repository root")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--labels", help="a file holding `gh label list --json name` output, or one label name per line")
    group.add_argument("--gh-labels", action="store_true", help="run `gh label list --search state:refining --json name` in --root")
    a = ap.parse_args(argv)
    labels: Optional[List[str]] = None
    note = ""
    if a.labels:
        try:
            text = Path(a.labels).read_text(encoding="utf-8")
            labels = [] if text.strip().lstrip("﻿") == "[]" else parse_labels(text)
            note = "" if labels is not None else "the labels file holds no label names"
        except (OSError, UnicodeDecodeError):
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
