#!/usr/bin/env python3
"""Lint a feature or epic issue body against the fixed format (docs/async-workflow/spec.md, sections 4 and 5).

Usage: python3 spec_lint.py [--config spec/workflow.yml] [--constitution spec/CONSTITUTION.md]
           [--design spec/DESIGN.md] [--kind feature|epic] [FILE]

FILE, or stdin, holds the issue body in Markdown; HTML comments are stripped first, so the templates' guidance
comments are never flagged. Checks, in this order, each printing one `spec: <code>: <what>` line when it fails:
    headings: every heading of the format, in order, no other `##` heading. placeholders: no `<...>` or TODO
    outside Rounds (`{id}` is fine). acceptance (feature): at least one check, each line a backticked command
    or `Manual:`. acceptance-allowlist (feature, --config): the first backticked command on each check line
    starts with an `allowed_commands` entry covering its first word, or its first two when the first is cd, uv,
    npm, go, python3, sh or bash. done-when: exactly one sentence (a dot inside a word does not end one).
    rules (--constitution): every `P<n>.<m>` id listed exists there. design (feature, --design whose status
    line starts `Design agreed:`): every component under Design (a backticked name, or the words before the
    colon on a `- ` line) is in the design's `## Components`. questions: `none` or empty, or every line is
    `<n>. <text> Default: <text>`; a feature with questions is not ready. size (feature): at most `max_checks`
    checks and components (config, default 8).
Exit 0 with `spec: ok`, 1 with one line per failing check, 2 for a usage error. Standard library only, 3.9+.
`read_config(path)` is the plugin's minimal reader for workflow.yml: `key: value` and `key:` + `  - item`.
"""
import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

FEATURE = ["Goal", "Scope (in and out)", "Acceptance", "Design", "Constitution rules", "Done when", "Questions",
           "Rounds"]
EPIC = ["Goal", "Scope", "Features", "Design", "Constitution rules", "Done when", "Questions"]
CHAIN_WORDS = ("cd", "uv", "npm", "go", "python3", "sh", "bash")
RULE_ID = re.compile(r"P\d+\.\d+")
TODO = re.compile(r"\bTODO\b")
Sections = Dict[str, List[str]]


def read_config(path: str) -> Dict[str, object]:
    """workflow.yml as a flat mapping: `key: value` gives a string, `key:` followed by `  - item` lines a list."""
    return parse_config(Path(path).read_text(encoding="utf-8"))


def parse_config(text: str) -> Dict[str, object]:
    """The one parser of workflow.yml text, shared by spec_lint, queue.py, runner.py and phase.py (R.5 G5). A UTF-8
    byte order mark is ignored; an indented `key: value` under a list is not a mapping and is skipped."""
    out: Dict[str, object] = {}
    current: Optional[str] = None
    for raw in text.lstrip("﻿").splitlines():
        line = raw.split(" #", 1)[0].rstrip() if " #" in raw else raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "\t")) and line.strip().startswith("- ") and current is not None:
            items = out[current]
            if isinstance(items, list):
                items.append(line.strip()[2:].strip().strip("'\""))
            continue
        if ":" not in line or line.startswith((" ", "\t")):
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        current = key.strip()
        out[current] = [] if value in ("", "[]") else value.strip("'\"")
    return out


def strip_comments(text: str) -> str:
    while True:
        start = text.find("<!--")
        if start < 0:
            return text
        end = text.find("-->", start + 4)
        text = text[:start] + (text[end + 3:] if end >= 0 else "")


def split_sections(text: str) -> Tuple[List[str], Sections]:
    """Level-2 headings in order, and their lines (lines before the first heading are dropped)."""
    order: List[str] = []
    sections: Sections = {}
    fenced = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            title = line[3:].strip()
            order.append(title)
            sections.setdefault(title, [])
        elif order:
            sections[order[-1]].append(line)
    return order, sections


def body_lines(sections: Sections, name: str) -> List[str]:
    return [l.strip() for l in sections.get(name, []) if l.strip()]


def unlist(line: str) -> str:
    head = line.split(" ", 1)
    numbered = len(head) == 2 and head[0].endswith(".") and head[0][:-1].isdigit()
    return line[2:].strip() if line.startswith(("- ", "* ")) else head[1].strip() if numbered else line


def backticked(line: str) -> List[str]:
    return [p.strip() for p in line.split("`")[1::2] if p.strip()]


def has_placeholder(line: str) -> bool:
    pos = line.find("<")
    while pos >= 0:
        end = line.find(">", pos + 1)
        if end < 0:
            return False
        inner = line[pos + 1:end]
        if inner and "<" not in inner and inner[0] != " " and inner[-1] != " ":
            return True
        pos = line.find("<", pos + 1)
    return False


def components(lines: List[str]) -> List[str]:
    out: List[str] = []
    for line in lines:
        if line.startswith(("- ", "* ")) and ":" in line:
            out.append(line[2:].split(":", 1)[0].replace("`", "").strip())
        else:
            out.extend(backticked(line))
    return [c for c in out if c]


def command_allowed(command: str, allowed: List[str]) -> bool:
    words = command.split()
    need = 2 if words and words[0] in CHAIN_WORDS else 1
    return bool(words) and any(len(e.split()) >= need and words[:len(e.split())] == e.split() for e in allowed)


def one_sentence(text: str) -> bool:
    if not text or text[-1] not in ".!?" or not any(c.isalnum() for c in text):
        return False
    ends = [i for i, c in enumerate(text) if c in ".!?" and (i + 1 == len(text) or text[i + 1].isspace())]
    return ends == [len(text) - 1]


def design_agreed(design: str) -> Tuple[bool, str]:
    """(status line starts `Design agreed:`, text of its `## Components` section)."""
    lines = design.splitlines()
    after_title = [l for l in lines[1:] if l.strip()] if lines and lines[0].startswith("# ") else []
    agreed = bool(after_title) and after_title[0].strip().startswith("Design agreed:")
    _order, sections = split_sections(design)
    return agreed, "\n".join(sections.get("Components", []))


def lint(text: str, kind: str, config: Dict[str, object], constitution: Optional[str],
         design: Optional[str]) -> List[str]:
    fails: List[str] = []
    feature = kind == "feature"
    expected = FEATURE if feature else EPIC
    order, sections = split_sections(strip_comments(text))
    if order != expected:
        missing = [h for h in expected if h not in order]
        extra = [h for h in order if h not in expected]
        what = ("missing %s" % ", ".join(missing)) if missing else ("unexpected %s" % ", ".join(extra)) if extra \
            else "out of order: %s" % " / ".join(order)
        fails.append("spec: headings: %s" % what)
    for name in expected:
        if name == "Rounds":
            continue
        bad = [l for l in body_lines(sections, name) if has_placeholder(l) or TODO.search(l)]
        if bad:
            fails.append("spec: placeholders: %s has a placeholder or TODO: %s" % (name, bad[0][:60]))
            break
    checks = [unlist(l) for l in body_lines(sections, "Acceptance")]
    commands = [backticked(c)[0] for c in checks if not c.startswith("Manual:") and backticked(c)]
    if feature:
        prose = [c for c in checks if not c.startswith("Manual:") and not backticked(c)]
        if not checks:
            fails.append("spec: acceptance: no checks under Acceptance")
        elif prose:
            fails.append("spec: acceptance: not a command or Manual: line: %s" % prose[0][:60])
        allowed = config.get("allowed_commands")
        if isinstance(allowed, list):
            denied = [c for c in commands if not command_allowed(c, allowed)]
            if denied:
                fails.append("spec: acceptance-allowlist: not in allowed_commands: %s" % denied[0][:60])
    done = " ".join(body_lines(sections, "Done when"))
    if not one_sentence(done):
        fails.append("spec: done-when: must be exactly one sentence, got: %s" % (done[:60] or "nothing"))
    if constitution is not None:
        known = set()
        for raw in constitution.splitlines():
            line = unlist(raw.strip()).lstrip("*")
            m = RULE_ID.match(line)
            if m and not line[m.end():m.end() + 1].isdigit():
                known.add(m.group(0))
        for line in body_lines(sections, "Constitution rules"):
            m = RULE_ID.search(line)
            if m is None or m.group(0) not in known:
                fails.append("spec: rules: not in the constitution: %s" % (m.group(0) if m else line[:60]))
                break
    named = components(body_lines(sections, "Design"))
    if feature and design is not None:
        agreed, comp_text = design_agreed(design)
        if agreed:
            unknown = [c for c in named if c.lower() not in comp_text.lower()]
            if unknown:
                fails.append("spec: design: not in the design's Components: %s" % unknown[0][:60])
    questions = [q for q in body_lines(sections, "Questions") if q != "Human decisions: none expected"]
    if not (len(questions) == 1 and questions[0].rstrip(".").lower() == "none"):
        bad_q = [q for q in questions if not well_formed_question(q)]
        if bad_q:
            fails.append('spec: questions: not "<n>. <text> Default: <text>": %s' % bad_q[0][:60])
        elif questions and feature:
            fails.append("spec: questions: a feature with open questions is not ready")
    if feature:
        raw_max = config.get("max_checks", "8")
        max_checks = int(raw_max) if isinstance(raw_max, str) and raw_max.isdigit() else 8
        if len(checks) > max_checks:
            fails.append("spec: size: %d acceptance checks, at most %d" % (len(checks), max_checks))
        elif len(named) > max_checks:
            fails.append("spec: size: %d components under Design, at most %d" % (len(named), max_checks))
    return fails


def well_formed_question(line: str) -> bool:
    head, _sep, rest = line.partition(". ")
    before, sep, default = rest.partition("Default:")
    return head.isdigit() and bool(sep) and bool(before.strip()) and bool(default.strip())


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config")
    ap.add_argument("--constitution")
    ap.add_argument("--design")
    ap.add_argument("--kind", default="feature", choices=("feature", "epic"))
    ap.add_argument("file", nargs="?")
    a = ap.parse_args(argv)
    text = Path(a.file).read_text(encoding="utf-8") if a.file else sys.stdin.read()
    config = read_config(a.config) if a.config else {}
    constitution = Path(a.constitution).read_text(encoding="utf-8") if a.constitution else None
    design = Path(a.design).read_text(encoding="utf-8") if a.design else None
    fails = lint(text, a.kind, config, constitution, design)
    print("\n".join(fails) if fails else "spec: ok")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
