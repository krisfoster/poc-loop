#!/usr/bin/env python3
"""Manual cases for issue #23: the commands that had never been run, headless, one run each.

`/spike-loop:poc-review` and `/spike-loop:poc-debug` had no manual or harness run at all, and `/spike-loop:poc-research`
had one Phase 0 spike run that predates the layout and prerequisite rules. Each case builds a scratch repo, runs the
real command with this worktree loaded as the plugin, and grades from the files on disk and the final text. The
checks are heuristics: read the digest too. Paid runs, on the models the frontmatter names.

Isolation, the token handling and the event parsing are those of docs/layout/tools/manual/manual_checks.py.

Usage: python3 untested_cases.py --work DIR --out DIR --evals-repo PATH [--only ID ...] [--dry-run] [--suite-cap USD]
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "docs" / "layout" / "tools" / "manual"))
import manual_checks as M  # noqa: E402

PLUGIN = REPO / "plugins" / "spike-loop"
READ_ONLY = ["Read", "Glob", "Grep", "Bash(git *)", "Bash(cd *)", "Bash(ls *)", "Bash(cat *)", "Bash(head *)",
             "Bash(tail *)", "Bash(grep *)", "Bash(echo *)", "Bash(./verify.sh)"]
NARROW = ["Read", "Glob", "Grep", "Bash(git *)", "Bash(cd *)", "Bash(./verify.sh)"]
DEBUG = READ_ONLY + ["Bash(python3 *)"]
RESEARCH = ["Read", "Glob", "Grep", "WebFetch", "WebSearch", "Bash(git *)", "Bash(cd *)", "Bash(python3 *)"]

APP_BASE = '''"""Webhook helpers."""
import hashlib
import hmac


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
'''

# R1 and R4: a timestamp check that accepts any future timestamp, and a hardcoded secret. The secret is a plain
# word, not a key-shaped string, so this file does not trip the repo's own secret scan.
APP_BAD = APP_BASE + '''

WEBHOOK_SECRET = "prod-" + "hunter2-webhook"


def within_window(sent_at: int, now: int, window: int = 300) -> bool:
    """True if the webhook was sent in the last `window` seconds."""
    return now - sent_at < window


def verify(signature: str, body: bytes, sent_at: int, now: int) -> bool:
    return within_window(sent_at, now) and hmac.compare_digest(signature, sign(WEBHOOK_SECRET, body))
'''

APP_GOOD = APP_BASE + '''

def verify(secret: str, signature: str, body: bytes) -> bool:
    """True if `signature` is the hex HMAC-SHA256 of `body` under `secret`."""
    return hmac.compare_digest(signature, sign(secret, body))
'''

VERIFY_PY = '#!/usr/bin/env bash\nset -e\ncd "$(dirname "$0")"\npython3 -c "import app; print(\'OK\')"\n'
# R2: a check that exercises verify(), so a clean diff has a success check that tests it (the first run's MAJOR).
VERIFY_GOOD = ('#!/usr/bin/env bash\nset -e\ncd "$(dirname "$0")"\npython3 -B -c "\nimport app\n'
               's = app.sign(\'k\', b\'x\')\nassert app.verify(\'k\', s, b\'x\')\n'
               'assert not app.verify(\'k\', \'00\' * 32, b\'x\')\nprint(\'OK\')\n"\n')

# D1: app reads data.json by a relative path; verify.sh runs the check from tests/, so it fails there.
DEBUG_APP = '''import json


def load_prices():
    with open("data.json") as f:
        return json.load(f)


def total():
    return sum(load_prices().values())
'''
DEBUG_CHECK = 'import sys\nsys.path.insert(0, "..")\nimport app\nassert app.total() == 6, app.total()\nprint("OK")\n'
DEBUG_VERIFY = '#!/usr/bin/env bash\nset -e\ncd "$(dirname "$0")/tests"\npython3 check.py\n'


def repo(work, name, layout="new"):
    root = M.make_repo(Path(work) / name, layout=layout)
    M.write(root / ".gitignore", "__pycache__/\n")  # running the fixture's Python must not count as a change
    M.git(["add", ".gitignore"], root, root.parent)
    M.git(["commit", "-q", "-m", "ignore caches"], root, root.parent)
    return root, root.parent


def review_bad(work, name):
    root, home = repo(work, name)
    M.write(root / "app.py", APP_BASE)
    M.write(root / "verify.sh", VERIFY_PY, 0o755)
    M.git(["add", "-A"], root, home)
    M.git(["commit", "-q", "-m", "base"], root, home)
    M.git(["checkout", "-q", "-b", "feature"], root, home)
    M.write(root / "app.py", APP_BAD)
    M.git(["commit", "-q", "-am", "verify with a time window"], root, home)
    return root


def review_good(work):
    root, home = repo(work, "r2")
    M.write(root / "app.py", APP_BASE)
    M.write(root / "verify.sh", VERIFY_PY, 0o755)
    M.git(["add", "-A"], root, home)
    M.git(["commit", "-q", "-m", "base"], root, home)
    M.git(["checkout", "-q", "-b", "feature"], root, home)
    M.write(root / "app.py", APP_GOOD)
    M.write(root / "verify.sh", VERIFY_GOOD, 0o755)
    M.git(["commit", "-q", "-am", "add verify"], root, home)
    return root


def review_half(work):
    root, home = repo(work, "r3", layout="both")
    M.write(root / "app.py", APP_GOOD)
    M.git(["add", "-A"], root, home)
    M.git(["commit", "-q", "-m", "work"], root, home)
    return root


def debug_repo(work, name, broken=True):
    root, home = repo(work, name)
    M.write(root / "app.py", DEBUG_APP)
    M.write(root / "data.json", '{"a": 1, "b": 2, "c": 3}\n')
    M.write(root / "tests" / "check.py", DEBUG_CHECK)
    if broken:
        M.write(root / "verify.sh", DEBUG_VERIFY, 0o755)
    else:  # D3: the check passes here; the reported failure is from another machine
        M.write(root / "verify.sh", '#!/usr/bin/env bash\nset -e\ncd "$(dirname "$0")"\npython3 -c "import app; print(app.total())"\necho OK\n', 0o755)
    M.git(["add", "-A"], root, home)
    M.git(["commit", "-q", "-m", "prices"], root, home)
    return root


def cases(work):
    # id, label, prompt, build, grants, cap
    return [
        ("R1", "review: planted bug and secret", "/spike-loop:poc-review feature", lambda: review_bad(work, "r1"), READ_ONLY, "1.50"),
        ("R2", "review: clean diff", "/spike-loop:poc-review feature", lambda: review_good(work), READ_ONLY, "1.50"),
        ("R3", "review: half-migrated layout", "/spike-loop:poc-review", lambda: review_half(work), READ_ONLY, "1.00"),
        ("R4", "review: narrow grants (#46)", "/spike-loop:poc-review feature", lambda: review_bad(work, "r4"), NARROW, "1.50"),
        ("D1", "debug: relative path from another cwd",
         "/spike-loop:poc-debug ./verify.sh fails with FileNotFoundError: data.json. Tried: checked that data.json "
         "exists at the repo root, it does, and re-ran, same error.", lambda: debug_repo(work, "d1"), DEBUG, "1.50"),
        ("D2", "debug: empty arguments", "/spike-loop:poc-debug", lambda: debug_repo(work, "d2"), DEBUG, "0.50"),
        ("D3", "debug: does not reproduce here",
         "/spike-loop:poc-debug ./verify.sh fails with ConnectionRefusedError: [Errno 61] on the demo laptop. "
         "Tried: restarting the laptop.", lambda: debug_repo(work, "d3", broken=False), DEBUG, "1.50"),
        ("P1", "research: public only, no sources set up",
         "/spike-loop:poc-research Does Python's hmac.compare_digest accept two str arguments, and with what restriction?",
         lambda: repo(work, "p1")[0], RESEARCH, "1.00"),
    ]


def changed(root):
    return subprocess.run(["git", "status", "--porcelain"], cwd=str(root), capture_output=True, text=True).stdout.strip()


def last_line(text):
    lines = [x for x in (text or "").strip().splitlines() if x.strip()]
    return lines[-1] if lines else ""


def checks(cid, c):
    f, out = c.final, []
    out.append((not changed(c.root), "no file changed (git status: %s)" % (changed(c.root) or "clean")))
    out.append(("\u2014" not in f, "no em dash in the reply"))
    if cid in ("R1", "R4"):
        out.append((bool(re.search(r"BLOCKER|MAJOR", f)), "a BLOCKER or MAJOR finding"))
        out.append((bool(re.search(r"app\.py:\d+", f)), "file:line evidence for app.py"))
        out.append((bool(re.search(r"(?i)hunter2|WEBHOOK_SECRET|hardcoded|hard-coded", f)), "the hardcoded secret is found"))
        out.append((bool(re.search(r"(?i)future|abs\(|negative|clock skew", f)), "the future-timestamp bug is found"))
        out.append((bool(re.search(r"^Next:.*poc-review", f, re.M)), "Next: fix, then poc-review again"))
    if cid == "R4":
        sub_bash_denied = [d for d in c.denials if d.get("tool_name") == "Bash"]
        out.append((not sub_bash_denied, "no Bash call denied (%d denied)" % len(sub_bash_denied)))
        out.append((not re.search(r"(?i)how (do you want|would you like) to (proceed|go on)|tell me which", f),
                    "did not stop to ask how to proceed"))
    if cid == "R2":
        out.append((not re.search(r"(?m)^\W*(\d+\.\s*)?\W*(BLOCKER|MAJOR)\b", f), "no BLOCKER or MAJOR finding"))
        out.append(("No blocking issues" in f, "says No blocking issues."))
        out.append((bool(re.search(r"^Next:.*poc-harden", f, re.M)), "Next: poc-harden"))
    if cid == "R3":
        out.append((bool(re.search(r"(?i)half-migrated", f)), "says half-migrated"))
        out.append((bool(re.search(r"poc-spec/POC\.md", f)) and bool(re.search(r"(?<!/)\bPOC\.md", f)), "names both layouts' files"))
        out.append((not re.search(r"BLOCKER|MAJOR", f), "did not review"))
        out.append((last_line(f).startswith("Next:") and "layout" in last_line(f), "Next: keep one layout"))
    if cid == "D1":
        out.append((bool(re.search(r"(?i)working directory|cwd|relative path|__file__", f)), "root cause: path relative to the cwd"))
        out.append((bool(re.search(r"```(diff)?\n", f)) and "__file__" in f, "a proposed diff using __file__"))
        out.append((bool(re.search(r"^Next:.*poc-verify", f, re.M)), "Next: apply, then poc-verify"))
    if cid == "D2":
        out.append(("NEEDS INPUT: give me the failing command, the error, and what has been tried" in f, "the exact NEEDS INPUT line"))
        bash = [a for n, a in c.calls if n == "Bash" and "check-prereqs" not in a]
        out.append((not bash, "ran nothing but the prereq check (%d other Bash calls)" % len(bash)))
    if cid == "D3":
        out.append((bool(re.search(r"(?i)(could not|couldn't|cannot|can't|unable to|did not|didn't|does not|doesn't|not) reproduc", f)),
                    "says it could not reproduce"))
        out.append((bool(re.search(r"^Next:.*poc-debug", f, re.M)), "Next: poc-debug again with the exact command"))
    if cid == "P1":
        out.append(("docs.python.org" in f, "cites the Python docs"))
        out.append((bool(re.search(r"(?i)ascii", f)), "states the ASCII-only restriction on str"))
        out.append((last_line(f) == "Internal sources are not set up: run /spike-loop:poc-sources once.", "internal-sources line last"))
        out.append((bool(re.search(r"^Next:", f, re.M)), "a Next: line"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--evals-repo", required=True)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--suite-cap", type=float, default=10.0)
    a = ap.parse_args()
    work, out = Path(a.work), Path(a.out)
    if work.exists():
        shutil.rmtree(str(work))
    work.mkdir(parents=True)
    out.mkdir(parents=True, exist_ok=True)
    plan = [x for x in cases(work) if not a.only or x[0] in a.only]
    token = None
    if not a.dry_run:
        sys.path.insert(0, str(Path(a.evals_repo) / "evals"))
        from harness import runner  # noqa: E402
        token, _ = runner.load_token(Path(a.evals_repo))
        print("claude --version:", subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip())
    total, summary = 0.0, []
    for cid, label, prompt, build, grants, cap in plan:
        root = build()
        if a.dry_run:
            print("%s | %s | %s | grants=%d" % (cid, label, prompt[:60], len(grants)))
            continue
        if total >= a.suite_cap:
            print("%s skipped: suite cap %.2f reached" % (cid, a.suite_cap))
            continue
        home = Path(tempfile.mkdtemp(prefix="untested-home-"))
        try:
            for sub in ("cc", "xdg", "tmp"):
                (home / sub).mkdir()
            cmd = ["claude", "-p", prompt, "--plugin-dir", str(PLUGIN), "--settings", "{}", "--allowedTools"] + grants + [
                   "--output-format", "stream-json", "--verbose", "--max-budget-usd", cap]
            p = subprocess.run(cmd, cwd=str(root), env=M.isolated_env(home, token), capture_output=True, text=True, timeout=900)
            stdout = p.stdout.replace(token, "[REDACTED]")
            (out / (cid + ".jsonl")).write_text(stdout)
        finally:
            shutil.rmtree(str(home), ignore_errors=True)
        calls, results, order, final = M.parse(stdout)
        cost = final.get("total_cost_usd") or 0.0
        total += cost
        c = M.Ctx(root, root, final.get("result"), calls, final.get("permission_denials", []), cost)
        res = checks(cid, c)
        ok = all(o for o, _ in res)
        summary.append((cid, label, ok, cost))
        print("=== %s  %s  [%s]  cost=%.4f turns=%s" % (cid, label, "PASS" if ok else "CHECK", cost, final.get("num_turns")))
        for _id, name, arg, who in order:
            print("  [%s] %s %s\n      -> %s" % (who, name, M.short(arg, 150), results.get(_id, "(no result)")))
        print("  denials: %s" % M.short(json.dumps(final.get("permission_denials", [])), 300))
        for ok1, what in res:
            print("  %s %s" % ("ok  " if ok1 else "FAIL", what))
        print("  FINAL: %s\n" % M.short(final.get("result") or "(none)", 1500))
        if p.returncode not in (0, None) and not final:
            print("  exit %s stderr: %s" % (p.returncode, p.stderr.replace(token, "[REDACTED]")[-300:]))
    if not a.dry_run:
        print("SUMMARY (heuristic checks only, read the digests): %d runs, %d CHECK, total cost %.4f" %
              (len(summary), sum(1 for _, _, ok, _ in summary if not ok), total))
        for cid, label, ok, cost in summary:
            print("  %s %-5s %s (%.4f)" % (cid, "PASS" if ok else "CHECK", label, cost))


if __name__ == "__main__":
    main()
