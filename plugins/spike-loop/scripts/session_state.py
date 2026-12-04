#!/usr/bin/env python3
"""SessionStart hook for Spike Loop: says at startup and after /clear whether the State recorded by
/spike-loop:poc-checkpoint still matches the repo (docs/handoff/spec.md, issue #49).

Standard library only, Python 3.9+. Run by hooks/hooks.json as
`python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/session_state.py"`.

What it does, and what it never does:
- Prints nothing and exits 0 unless the project is a Spike Loop PoC whose last LOG.md entry has a
  State line. Any error also prints nothing: a hook must never break a session start.
- Read-only: every git call is `git -c core.fsmonitor=false --no-optional-locks -C <root> ...`
  with a timeout, so it never refreshes the index or starts a monitor program from the repo's config.
  When the repo's own config sets a key that makes git run a program (a clean or smudge filter,
  core.fsmonitor, a gpg program, log.showSignature, a diff command), it prints nothing and runs no
  status at all.
- Prints one line, as SessionStart `additionalContext` JSON, and no file contents. The only text it
  takes from LOG.md is the entry date and the resume field, and the resume field is repeated only
  when it is a /spike-loop: command or a poc-spec/handoffs/ path (LOG.md is user-written).

The block between the "shared rules" markers is an exact copy of the reference rules in
docs/handoff/tools/check_git_rules.py, which that script and its mutation check test. A unit test
fails if the copies differ, so change both together.

Usage: python3 session_state.py [--root DIR] [--plain]
  --root   project directory (default: $CLAUDE_PROJECT_DIR, else the working directory)
  --plain  print the line as plain text instead of hook JSON
"""
import argparse
import json
import os
import re
import subprocess
import sys

SAFE_RESUME = re.compile(r"^(/spike-loop:poc-[a-z]+( [A-Za-z0-9 ._-]{0,60})?|poc-spec/handoffs/[A-Za-z0-9._-]{1,80}\.md)$")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?")  # only the entry's date is repeated, never its title
MAX_LOG = 200000


# ---- shared rules: begin. Identical in docs/handoff/tools/check_git_rules.py and scripts/session_state.py ----
# The exclusions, as the spec defines them. Paths are relative to the repo root.
EXCLUDE = {
    "new": ["poc-spec", ".claude", "SUMMARY.md"],
    "old": ["POC.md", "LOG.md", "SUMMARY.md", ".claude"],
}
FIELDS = ["branch", "at", "uncommitted", "unmerged worktrees", "waiting on you", "resume"]
NOT_REPO = "not a git repo"
LISTED = 5
TIMEOUT = 5
ENV = dict(os.environ)
# Config keys that make a read-only git command run a program. A repo copied or unpacked with its .git
# directory can carry them, so the State is not gathered when the repo's own config sets one.
PROGRAM_KEYS = re.compile(r"^(core\.fsmonitor|filter\..+\.(clean|smudge|process)|gpg\.(.+\.)?program"
                          r"|log\.showsignature|diff\.external|diff\..+\.(textconv|command))$")
REPO_SCOPES = ("local", "worktree")


def repo_programs(root):
    """Keys in the repo's own config (its .git/config, a worktree's config and their includes) that
    could make git run a program. Reading config runs nothing. Unreadable config counts as a key."""
    rc, out = git(root, "config", "--show-scope", "-z", "--get-regexp", ".")
    if rc not in (0, 1):
        return ["(git config unreadable)"]
    parts = out.split("\0")
    found = []
    for scope, entry in zip(parts[0::2], parts[1::2]):
        key = entry.split("\n", 1)[0]  # git prints names lowercased
        if scope in REPO_SCOPES and PROGRAM_KEYS.match(key):
            found.append(key)
    return found


def git(cwd_root, *args):
    """git --no-optional-locks -C <root> ..., as the spec runs it. Returns (rc, stdout).
    core.fsmonitor is off, so a repo's own config cannot start a monitor program."""
    p = subprocess.run(["git", "-c", "core.fsmonitor=false", "--no-optional-locks", "-C", cwd_root, *args],
                       capture_output=True, text=True, env=ENV, timeout=TIMEOUT)
    return p.returncode, p.stdout


def pathspec(layout):
    return ["--", "."] + [":(exclude)" + p for p in EXCLUDE[layout]]


def porcelain_paths(out):
    paths = []
    for line in out.splitlines():
        if not line.strip():
            continue
        path = line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        paths.append(path)
    return paths


def worktree_entries(root):
    rc, out = git(root, "worktree", "list", "--porcelain")
    entries, cur = [], None
    for line in out.splitlines():
        if line.startswith("worktree "):
            cur = {"path": line[len("worktree "):], "branch": None, "head": None, "detached": False}
            entries.append(cur)
        elif cur is not None and line.startswith("branch "):
            cur["branch"] = line[len("branch "):].replace("refs/heads/", "", 1)
        elif cur is not None and line.startswith("HEAD "):
            cur["head"] = line[len("HEAD "):]
        elif cur is not None and line == "detached":
            cur["detached"] = True
    return entries


def gather(root, layout):
    """The State values, plus the full uncommitted list the reader needs for its comparison."""
    rc, out = git(root, "rev-parse", "--is-inside-work-tree")
    if rc or out.strip() != "true":
        return {f: NOT_REPO for f in FIELDS[:4]}, []
    branch = git(root, "branch", "--show-current")[1].strip() or "detached"
    rc, sha = git(root, "rev-parse", "--short", "HEAD")
    at = sha.strip() if rc == 0 else "no commits"
    paths = porcelain_paths(git(root, "status", "--porcelain", *pathspec(layout))[1])
    if paths:
        # A path git prints in quotes (spaces, `;`, other unusual characters) is counted, not listed,
        # so it cannot break the `; ` and `, ` separators.
        listable = [p for p in paths if not p.startswith('"')][:LISTED]
        shown = ", ".join(listable + (["..."] if len(paths) > len(listable) else []))
        uncommitted = "%d paths: %s" % (len(paths), shown) if listable else "%d paths: ..." % len(paths)
    else:
        uncommitted = "none"
    entries = worktree_entries(root)
    main = os.path.realpath(entries[0]["path"])
    under = os.path.join(main, ".claude", "worktrees") + os.sep
    me = os.path.realpath(root)
    names = []
    for e in entries[1:]:
        p = os.path.realpath(e["path"])
        if not p.startswith(under) or p == me:
            continue
        if e["branch"]:
            ref, name = e["branch"], e["branch"]
        else:
            ref = e["head"]
            name = "detached " + git(e["path"], "rev-parse", "--short", "HEAD")[1].strip()
        commits = at != "no commits" and bool(git(root, "log", "--oneline", ref, "--not", "HEAD")[1].strip())
        dirty = bool(git(e["path"], "status", "--porcelain")[1].strip())
        if commits or dirty:
            names.append(name + (" (uncommitted)" if dirty else ""))
    worktrees = ", ".join(names) if names else "none"
    return {"branch": branch, "at": at, "uncommitted": uncommitted, "unmerged worktrees": worktrees}, paths


def parse_state(line):
    """The six State fields, or ValueError for a line that is not a well-formed State."""
    if not line.startswith("- State: "):
        raise ValueError("not a State line")
    out = {}
    for part in line[len("- State: "):].split("; "):
        k, _, v = part.partition(": ")
        out[k] = v
    if list(out) != FIELDS:
        raise ValueError("fields %s" % list(out))
    return out


def recorded_paths(value):
    if value in ("none", NOT_REPO):
        return 0, []
    count, _, rest = value.partition(" paths: ")
    shown = [p for p in rest.split(", ") if p != "..."]
    return int(count), shown


def stale_reasons(recorded, root, layout):
    """What differs between a recorded State and the repo now. Empty means fresh."""
    now, now_paths = gather(root, layout)
    reasons = []
    if recorded["branch"] != now["branch"]:
        reasons.append("branch")
    rec_at, now_at = recorded["at"], now["at"]
    special = ("no commits", NOT_REPO)
    if rec_at in special or now_at in special:
        if rec_at != now_at:
            reasons.append("commit")
    else:
        rc, _ = git(root, "merge-base", "--is-ancestor", rec_at, "HEAD")
        if rc != 0:
            reasons.append("recorded commit not in history")
        elif git(root, "log", "--oneline", "%s..HEAD" % rec_at, *pathspec(layout))[1].strip():
            reasons.append("commits outside the docs folder")
    if now_at != NOT_REPO:
        count, shown = recorded_paths(recorded["uncommitted"])
        if count != len(now_paths) or any(p not in now_paths for p in shown):
            reasons.append("uncommitted")
    return reasons
# ---- shared rules: end ----


def repo_root(start):
    try:
        rc, out = git(start, "rev-parse", "--show-toplevel")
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
    """The line to show, or None."""
    layout = docs_layout(root)
    if layout is None:
        return None
    if layout == "both":
        return ("Spike Loop: POC.md or LOG.md exist both at the repo root and under poc-spec/. "
                "Run /spike-loop:poc-help before resuming.")
    log = os.path.join(root, "poc-spec" if layout == "new" else ".", "LOG.md")
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            heading, state = last_entry(fh.read(MAX_LOG))
    except OSError:
        return None
    if not state:
        return None
    try:
        recorded = parse_state(state)
    except ValueError:
        return None
    # A repo whose own config names a program for git to run (a filter, a monitor, a signature
    # check) is not checked at all, in its main checkout or any worktree: git status could run it.
    if repo_programs(root) or any(repo_programs(e["path"]) for e in worktree_entries(root)[1:]):
        return None
    m = DATE.match(heading or "")
    date = m.group(0) if m else "the last log entry"
    reasons = stale_reasons(recorded, root, layout)
    if reasons:
        return ("Spike Loop: the State from %s may be stale (%s differs). "
                "Run /spike-loop:poc-help before resuming." % (date, ", ".join(reasons)))
    line = "Spike Loop: the State from %s matches the repo." % date
    resume = recorded.get("resume", "").strip()
    if SAFE_RESUME.match(resume):
        line += " Resume: %s" % resume
    return line


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root")
    ap.add_argument("--plain", action="store_true")
    args = ap.parse_args(argv)
    start = args.root or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        line = message(repo_root(start))
    except Exception:  # noqa: BLE001  a hook must never fail a session start
        line = None
    if line:
        if args.plain:
            print(line)
        else:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": line}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
