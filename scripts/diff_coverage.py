#!/usr/bin/env python3
"""Line coverage of new or changed code, for /spike-loop:poc-harden (docs/constitutions/spec.md, design 3).

Usage: python3 diff_coverage.py --root <repo root> --dir <PoC directory, relative> --base <full sha | empty>
           --report <path, relative to --dir> --format lcov|gocover --lang python|node|go --floor 80
           [--exclude <glob>]...

New or changed lines are those `git diff` reports between the base and the working tree, plus every line
of untracked files that are not ignored. Only source files of the language count; tests, config files,
generated Go files and dependency or build directories never do. A counted file missing from the report
counts its non-blank, non-comment new lines as uncovered.

Prints a result line, then up to ten files with uncovered new lines:
    coverage: 74.1% of 212 new lines covered (floor 80%): below
    service/app/handler.py: 31 of 60 covered, missing 40-52, 88
Result words: ok, below, none (no new executable lines), unmeasured (<reason>).
Exit 0 for ok and none, 1 for below and unmeasured, 2 for a usage error. Paths are relative to the
repo root. Reads only; writes nothing. Standard library only, Python 3.9+.
"""
import argparse
import fnmatch
import math
import os
import re
import subprocess
import sys
from pathlib import Path

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
GIT_SAFE = ["-c", "diff.mnemonicPrefix=false", "-c", "diff.noprefix=false", "-c", "core.quotePath=false",
            "-c", "color.ui=false", "-c", "color.diff=false"]
EXTENSIONS = {"python": (".py",), "node": (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"), "go": (".go",)}
ALWAYS_EXCLUDED_DIRS = (".venv", "venv", "node_modules", "poc-spec", ".git", "__pycache__")  # at any depth
TOP_EXCLUDED_DIRS = ("vendor", "dist", "build", "coverage")  # only directly under the PoC directory
RUNTIME_RE = {  # a file missing from the report counts only if it has code that runs (a heuristic)
    "go": re.compile(r"^func ", re.M),
    "node": re.compile(r"\bfunction\b|\bclass\b|\bconst\b|\blet\b|\bvar\b|\breturn\b|=>|\bexport default\b"),
}
TEST_GLOBS = {"python": ("test_*.py", "*_test.py", "conftest.py"),
              "node": ("*.test.*", "*.spec.*"),
              "go": ("*_test.go",)}
TEST_DIRS = {"python": ("tests",), "node": ("__tests__",), "go": ()}
CONFIG_GLOBS = ("*.config.*", "noxfile.py", "setup.py")
GO_GENERATED_RE = re.compile(r"^// Code generated .* DO NOT EDIT\.$")
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
GOCOVER_RE = re.compile(r"^(.+):(\d+)\.(\d+),(\d+)\.(\d+) (\d+) (\d+)$")
CLOSING_ONLY_RE = re.compile(r"^[\s\}\)\];,]*$")
FILES_SHOWN = 10


class Unmeasured(Exception):
    pass


# ---------------------------------------------------------------- git

def git(root, *args, check=True):
    r = subprocess.run(["git", "--no-optional-locks", "-C", str(root)] + GIT_SAFE + list(args),
                       capture_output=True)
    if check and r.returncode != 0:
        raise Unmeasured("git %s failed: %s" % (args[0], r.stderr.decode("utf-8", "replace").strip()[:120]))
    return r


def unquote(path):
    """Undo git's C-style quoting of a path ("a\\tb" or octal escapes), which core.quotePath=false does
    not switch off for control characters and quotes."""
    if not (path.startswith('"') and path.endswith('"')):
        return path
    raw = path[1:-1].encode("latin-1", "backslashreplace").decode("unicode_escape").encode("latin-1")
    return raw.decode("utf-8", "replace")


def check_base(root, base):
    if base == "empty":
        return EMPTY_TREE
    if git(root, "cat-file", "-e", "%s^{commit}" % base, check=False).returncode != 0:
        raise Unmeasured("base not found: %s is not a commit in this repository" % base[:12])
    if git(root, "merge-base", "--is-ancestor", base, "HEAD", check=False).returncode != 0:
        raise Unmeasured("base not found: %s is not an ancestor of HEAD (rebased or reset?)" % base[:12])
    return base


def new_lines(root, base, pocdir):
    """{repo-relative path: set of new or changed line numbers} for tracked and untracked files."""
    out = {}
    diff = git(root, "diff", "--no-color", "--no-ext-diff", "--no-renames", "-U0", base, "--", pocdir).stdout
    current = None
    for raw in diff.decode("utf-8", "replace").splitlines():
        if raw.startswith("+++ "):
            target = unquote(raw[4:].rstrip("\t"))
            current = None if target == "/dev/null" else target[2:] if target.startswith("b/") else target
            continue
        if current is None:
            continue
        m = HUNK_RE.match(raw)
        if m:
            start, count = int(m.group(1)), 1 if m.group(2) is None else int(m.group(2))
            out.setdefault(current, set()).update(range(start, start + count))
    listed = git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", pocdir).stdout
    for rel in listed.decode("utf-8", "replace").split("\0"):
        if not rel:
            continue
        p = Path(root) / rel
        if p.is_file():
            try:
                n = len(p.read_text(encoding="utf-8", errors="replace").splitlines())
            except OSError:
                continue
            out.setdefault(rel, set()).update(range(1, n + 1))
    return {k: v for k, v in out.items() if v}


# ---------------------------------------------------------------- which files count

def counted(rel, lang, pocdir, extra_excludes, root):
    if not rel.endswith(EXTENSIONS[lang]):
        return False
    inner = rel if pocdir in (".", "") else rel[len(pocdir.rstrip("/")) + 1:] if rel.startswith(pocdir.rstrip("/") + "/") else None
    if inner is None:
        return False
    parts = inner.split("/")
    name = parts[-1]
    if any(p in ALWAYS_EXCLUDED_DIRS or p in TEST_DIRS[lang] for p in parts[:-1]):
        return False
    if len(parts) > 1 and parts[0] in TOP_EXCLUDED_DIRS:
        return False
    if lang == "node" and name.endswith(".d.ts"):
        return False
    for g in extra_excludes:
        if g.endswith("/") and (g.rstrip("/") in parts[:-1] or inner.startswith(g)):
            return False
    if any(fnmatch.fnmatch(name, g) for g in TEST_GLOBS[lang] + CONFIG_GLOBS):
        return False
    if any(fnmatch.fnmatch(inner, g) or fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(name, g) for g in extra_excludes):
        return False
    if lang == "go":
        try:
            first = (Path(root) / rel).read_text(encoding="utf-8", errors="replace").splitlines()[:1]
        except OSError:
            first = []
        if first and GO_GENERATED_RE.match(first[0].strip()):
            return False
    return True


def code_lines(text, lang):
    """Line numbers that are neither blank, nor comments, nor only closing brackets (a heuristic)."""
    out, in_block = set(), False
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if lang == "python":
            if not s or s.startswith("#"):
                continue
        else:
            if in_block:
                if "*/" in s:
                    in_block = False
                    s = s.split("*/", 1)[1].strip()
                else:
                    continue
            if s.startswith("/*"):
                if "*/" not in s[2:]:
                    in_block = True
                    continue
                s = s.split("*/", 1)[1].strip()
            if not s or s.startswith("//"):
                continue
            if lang == "go" and (s.startswith("package ") or s.startswith("import")):
                continue
        if CLOSING_ONLY_RE.match(s):
            continue
        out.add(n)
    return out


# ---------------------------------------------------------------- reports

def inside(root, path):
    """Repo-relative path for an absolute or root-resolved path inside the repo, else None."""
    try:
        return Path(os.path.realpath(str(path))).relative_to(Path(os.path.realpath(str(root)))).as_posix()
    except ValueError:
        return None


def read_lcov(text, root, pocdir):
    data, current, seen_record = {}, None, False
    for line in text.splitlines():
        if line.startswith("SF:"):
            sf = line[3:].strip()
            p = Path(sf) if os.path.isabs(sf) else Path(root) / pocdir / sf
            current = inside(root, p)
            seen_record = True
            if current is not None:
                data.setdefault(current, {})
        elif line.startswith("DA:") and current is not None:
            fields = line[3:].split(",")
            n, hits = int(fields[0]), int(float(fields[1]))
            data[current][n] = data[current].get(n, False) or hits > 0
        elif line == "end_of_record":
            current = None
    if not seen_record:
        raise Unmeasured("report could not be read: no SF: records")
    return data, []


def go_modules(root, pocdir):
    """[(module path, repo-relative module directory)], longest module path first."""
    mods = []
    base = Path(root) / pocdir
    for dirpath, dirnames, filenames in os.walk(str(base)):
        dirnames[:] = [d for d in dirnames if d not in ALWAYS_EXCLUDED_DIRS]
        if "go.mod" in filenames:
            for line in (Path(dirpath) / "go.mod").read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("module "):
                    mods.append((line.split(None, 1)[1].strip().strip('"'), inside(root, dirpath) or "."))
                    break
    return sorted(mods, key=lambda m: -len(m[0]))


def read_gocover(text, root, pocdir):
    lines = text.splitlines()
    if not lines or not lines[0].startswith("mode: "):
        raise Unmeasured("report could not be read: no mode: line")
    mods, data, unmapped, texts = go_modules(root, pocdir), {}, [], {}
    for line in lines[1:]:
        if not line.strip():
            continue
        m = GOCOVER_RE.match(line.strip())
        if not m:
            raise Unmeasured("report could not be read: %r" % line[:60])
        name, l1, _c1, l2, _c2, _stmts, count = m.groups()
        rel = None
        if os.path.isabs(name):
            rel = inside(root, name)
        else:
            for mod, moddir in mods:
                if name.startswith(mod + "/"):
                    rest = name[len(mod) + 1:]
                    rel = rest if moddir == "." else "%s/%s" % (moddir, rest)
                    break
        if rel is None:
            if name not in unmapped:
                unmapped.append(name)
            continue
        if rel not in texts:
            try:
                texts[rel] = code_lines((Path(root) / rel).read_text(encoding="utf-8", errors="replace"), "go")
            except OSError:
                texts[rel] = set()
        file_data = data.setdefault(rel, {})
        for n in range(int(l1), int(l2) + 1):
            if n in texts[rel]:
                file_data[n] = file_data.get(n, False) or int(count) > 0
    return data, unmapped


# ---------------------------------------------------------------- result

def ranges(nums):
    out, nums = [], sorted(nums)
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else "%d-%d" % (nums[i], nums[j]))
        i = j + 1
    return ", ".join(out)


def measure(a):
    root = os.path.realpath(a.root)
    pocdir = os.path.normpath(a.dir or ".")
    if os.path.isabs(pocdir) or pocdir == ".." or pocdir.startswith("../"):
        raise Unmeasured("--dir must be a directory inside the repo, relative to its root")
    base = check_base(root, a.base)
    report = Path(root) / pocdir / a.report
    if not report.is_file():
        raise Unmeasured("no report at %s" % (a.report if pocdir == "." else "%s/%s" % (pocdir, a.report)))
    try:
        text = report.read_text(encoding="utf-8", errors="replace")
        data, unmapped = (read_lcov if a.format == "lcov" else read_gocover)(text, root, pocdir)
    except (ValueError, IndexError) as exc:
        raise Unmeasured("report could not be read: %s" % exc)
    changed = new_lines(root, base, pocdir)
    files = []
    for rel in sorted(changed):
        if not counted(rel, a.lang, pocdir, a.exclude, root):
            continue
        new = changed[rel]
        if rel in data:
            execu = {n for n in new if n in data[rel]}
            covered = {n for n in execu if data[rel][n]}
            missing_from_report = False
        else:
            try:
                text = (Path(root) / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            if a.lang in RUNTIME_RE and not RUNTIME_RE[a.lang].search(text):
                continue  # types or constants only: nothing a test could run, so never in a report
            execu, covered, missing_from_report = new & code_lines(text, a.lang), set(), True
        if execu:
            files.append((rel, execu, covered, missing_from_report))
    return files, unmapped


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", required=True)
    ap.add_argument("--dir", default=".")
    ap.add_argument("--base", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--format", required=True, choices=("lcov", "gocover"))
    ap.add_argument("--lang", required=True, choices=sorted(EXTENSIONS))
    ap.add_argument("--floor", type=float, default=80.0)
    ap.add_argument("--exclude", action="append", default=[])
    a = ap.parse_args(argv)
    floor_text = ("%g" % a.floor) + "%"
    try:
        files, unmapped = measure(a)
    except Unmeasured as exc:
        print("coverage: unmeasured (%s)" % exc)
        return 1
    total = sum(len(f[1]) for f in files)
    covered = sum(len(f[2]) for f in files)
    if total == 0:
        print("coverage: no new executable lines (floor %s): none" % floor_text)
        code = 0
    else:
        pct = 100.0 * covered / total
        word = "ok" if pct >= a.floor else "below"
        shown = math.floor(pct * 10) / 10  # never round 79.99 up to 80.0
        print("coverage: %.1f%% of %d new lines covered (floor %s): %s" % (shown, total, floor_text, word))
        code = 0 if word == "ok" else 1
    worst = sorted((f for f in files if f[1] - f[2]), key=lambda f: (-len(f[1] - f[2]), f[0]))
    for rel, execu, cov, missing in worst[:FILES_SHOWN]:
        if missing:
            print("%s: 0 of %d covered (not in the report)" % (rel, len(execu)))
        else:
            print("%s: %d of %d covered, missing %s" % (rel, len(cov), len(execu), ranges(execu - cov)))
    for name in unmapped[:FILES_SHOWN]:
        print("not mapped to a file: %s" % name)
    return code


if __name__ == "__main__":
    sys.exit(main())
