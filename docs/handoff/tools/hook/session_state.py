"""Spike prototype for issue #28: what a SessionStart hook would print at the start of a session.

Not shipped. It reuses the reference rules in docs/handoff/tools/check_git_rules.py, so the hook and
the check cannot drift. A shipped version would be one self-contained file under scripts/.

Rules it keeps:
- Prints nothing, and exits 0, unless the project is a Spike Loop PoC whose last LOG.md entry has a
  State line. Any error also prints nothing: a hook must never break a session start.
- Read-only: every git call is `git --no-optional-locks -C <root> ...` with a timeout.
- Prints at most two lines and no file contents. The only text it takes from LOG.md is the entry
  date and the resume field, and the resume field is printed only when it is a /spike-loop: command
  or a poc-spec/handoffs/ path (LOG.md is user-written, so anything else is not repeated).

Usage: python3 session_state.py [--root DIR]   (default: $CLAUDE_PROJECT_DIR, else the working directory)
"""
import argparse
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import check_git_rules as rules  # noqa: E402

TIMEOUT = 5
SAFE_RESUME = re.compile(r"^(/spike-loop:poc-[a-z]+( [A-Za-z0-9 ._-]{0,60})?|poc-spec/handoffs/[A-Za-z0-9._-]{1,80}\.md)$")


def _git_with_timeout(cwd_root, *args):
    p = subprocess.run(["git", "--no-optional-locks", "-C", cwd_root, *args],
                       capture_output=True, text=True, env=rules.ENV, timeout=TIMEOUT)
    return p.returncode, p.stdout


rules.git = _git_with_timeout


def repo_root(start):
    try:
        rc, out = rules.git(start, "rev-parse", "--show-toplevel")
    except (OSError, subprocess.SubprocessError):
        return start
    return out.strip() if rc == 0 and out.strip() else start


def docs_layout(root):
    new = any(os.path.isfile(os.path.join(root, "poc-spec", f)) for f in ("POC.md", "LOG.md"))
    old = any(os.path.isfile(os.path.join(root, f)) for f in ("POC.md", "LOG.md"))
    if new and old:
        return "both"
    return "new" if new else "old" if old else None


def last_entry(log_text):
    """(date heading, State line or None) of the last `## ` entry."""
    heading, state = None, None
    for line in log_text.splitlines():
        if line.startswith("## "):
            heading, state = line[3:].strip(), None
        elif heading is not None and line.startswith("- State: "):
            state = line
    return heading, state


def message(root):
    layout = docs_layout(root)
    if layout is None:
        return []
    if layout == "both":
        return ["Spike Loop: POC.md or LOG.md exist both at the repo root and under poc-spec/. "
                "Run /spike-loop:poc-help before resuming."]
    log = os.path.join(root, "poc-spec" if layout == "new" else ".", "LOG.md")
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            heading, state = last_entry(fh.read(200000))
    except OSError:
        return []
    if not state:
        return []
    try:
        recorded = rules.parse_state(state)
    except (AssertionError, ValueError):
        return []
    date = re.sub(r"[^0-9A-Za-z :._-]", "", (heading or "")[:40])
    reasons = rules.stale_reasons(recorded, root, layout)
    if reasons:
        return ["Spike Loop: the State from %s may be stale (%s differs). "
                "Run /spike-loop:poc-help before resuming." % (date, ", ".join(reasons))]
    resume = recorded.get("resume", "").strip()
    line = "Spike Loop: the State from %s matches the repo." % date
    if SAFE_RESUME.match(resume):
        line += " Resume: %s" % resume
    return [line]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root")
    args = ap.parse_args()
    start = args.root or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        lines = message(repo_root(start))
    except Exception:  # noqa: BLE001  a hook must never fail a session start
        lines = []
    for line in lines[:2]:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
