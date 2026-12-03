"""Issue #26 spike: does a mutation run limited to new code catch what line coverage misses, and how long does it take?

Usage: python3 mutation_trial.py <spike-loop checkout> <empty output dir>
Needs uv, node and npm, go and git on PATH, plus network access the first time. It installs pinned tools into the
output dir only (gremlins with go install, Stryker and vitest with npm, mutmut through uv run --with).

For each of Python, Node and Go it builds four small git repos. Each has a base commit (the harden fixture's legacy
code) and a feature commit adding `classify` (from evals/fixtures/harden-py-ok) and tests:
  partial: the harden-py-ok tests, no 'large' case
  padded:  partial plus one assertion-free call that covers the 'large' branch
  full:    every branch and the boundaries, asserted
  hollow:  the same calls as full, with no assertions
Then, per repo, it measures line coverage of the new file, then runs the mutation tool on the files changed since
the base, three times, and prints a Markdown table (also saved as results.json in the output dir).
"""
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

MUTMUT = "mutmut==3.9.0"
GREMLINS = "github.com/go-gremlins/gremlins/cmd/gremlins@v0.7.0"
NODE_DEPS = ["vitest@5.1.2", "@vitest/coverage-v8@5.1.2", "@stryker-mutator/core@10.1.1",
             "@stryker-mutator/vitest-runner@10.1.1"]
REPEATS = 3
VARIANTS = ("partial", "padded", "full", "hollow")
PARTIAL = [(-1, "negative"), (0, "zero"), (3, "small")]
FULL = [(-1, "negative"), (0, "zero"), (1, "small"), (3, "small"), (9, "small"), (10, "large"), (15, "large")]


def cases(variant):
    """(input, expected or None for no assertion) pairs."""
    if variant == "partial":
        return list(PARTIAL)
    if variant == "padded":
        return PARTIAL + [(15, None)]
    if variant == "full":
        return list(FULL)
    return [(n, None) for n, _ in FULL]


def run(cmd, cwd, check=False):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and p.returncode:
        sys.exit("%s failed in %s:\n%s%s" % (" ".join(cmd), cwd, p.stdout, p.stderr))
    return p.returncode, p.stdout + p.stderr


def new_repo(d):
    d.mkdir(parents=True)
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "spike@example.invalid"],
                 ["config", "user.name", "spike"]):
        run(["git", *args], d, check=True)


def commit(d, msg):
    run(["git", "add", "-A"], d, check=True)
    run(["git", "commit", "-q", "-m", msg], d, check=True)


def new_files(d, pattern):
    _, out = run(["git", "diff", "--name-only", "HEAD~1", "HEAD"], d)
    return [f for f in out.split() if re.search(pattern, f)]


def timed(cmd, cwd):
    t = time.monotonic()
    rc, out = run(cmd, cwd)
    return time.monotonic() - t, rc, out


# ---------------- Python: mutmut ----------------
def py_build(fix, d, variant):
    new_repo(d)
    for f in ("pyproject.toml", "uv.lock"):
        shutil.copy(fix / "harden-py-base" / f, d / f)
    shutil.copytree(fix / "harden-py-base" / "pkg", d / "pkg")
    (d / ".gitignore").write_text(".venv/\nmutants/\n__pycache__/\n.coverage\n")
    commit(d, "base")
    shutil.copy(fix / "harden-py-ok" / "pkg" / "feature.py", d / "pkg")
    (d / "tests").mkdir()
    lines = ["from pkg.feature import classify", ""]
    for i, (n, want) in enumerate(cases(variant)):
        lines += ["", "def test_%d() -> None:" % i,
                  "    classify(%d)" % n if want is None else "    assert classify(%d) == %r" % (n, want)]
    (d / "tests" / "test_feature.py").write_text("\n".join(lines) + "\n")
    commit(d, "feature")
    # mutmut 3 mutates whole files: list the new source files, and keep its mutants/ copy out of pytest's way.
    pp = d / "pyproject.toml"
    pp.write_text(pp.read_text() + '\n[tool.mutmut]\nsource_paths = %s\npytest_add_cli_args_test_selection = ["tests/"]\n'
                  '\n[tool.pytest.ini_options]\nnorecursedirs = ["mutants", ".venv"]\n'
                  % json.dumps(new_files(d, r"^pkg/.*\.py$")))
    run(["uv", "sync", "-q"], d, check=True)


def py_cov(d):
    _, out = run(["uv", "run", "python", "-m", "pytest", "-q", "--cov=pkg", "--cov-report=term"], d)
    return float(re.search(r"pkg/feature\.py\s+\d+\s+\d+\s+(\d+)%", out).group(1))


def py_mut(d):
    shutil.rmtree(d / "mutants", ignore_errors=True)
    secs, _, out = timed(["uv", "run", "--with", MUTMUT, "mutmut", "run"], d)
    last = [l for l in re.split(r"[\r\n\u2800-\u28ff]", out) if "\U0001f389" in l][-1]
    # killed, no tests, timeout, suspicious, survived, skipped
    n = [int(x) for x in re.findall(r"\d+", last.split("\U0001f389", 1)[1])]
    return secs, dict(killed=n[0] + n[2], survived=n[3] + n[4], nocov=n[1])


# ---------------- Node: Stryker with vitest ----------------
NODE_SRC = """export function classify(n: number): string {
  if (n < 0) return "negative";
  if (n === 0) return "zero";
  if (n < 10) return "small";
  return "large";
}
"""
NODE_LEGACY = """export function legacyTotal(values: number[]): number {
  let total = 0;
  for (const v of values) total += v;
  return total;
}
"""


def node_build(fix, d, variant, shared):
    new_repo(d)
    (d / "src").mkdir()
    (d / "src" / "existing.ts").write_text(NODE_LEGACY)
    (d / ".gitignore").write_text("node_modules/\n.stryker-tmp/\nreports/\ncoverage/\n")
    commit(d, "base")
    (d / "src" / "feature.ts").write_text(NODE_SRC)
    t = ['import { test, expect } from "vitest";', 'import { classify } from "../src/feature";', ""]
    for i, (n, want) in enumerate(cases(variant)):
        body = "classify(%d);" % n if want is None else 'expect(classify(%d)).toBe("%s");' % (n, want)
        t.append('test("c%d", () => { %s });' % (i, body))
    (d / "test").mkdir()
    (d / "test" / "feature.test.ts").write_text("\n".join(t) + "\n")
    commit(d, "feature")
    for f in ("package.json", "package-lock.json"):
        shutil.copy(shared / f, d / f)
    shutil.copytree(shared / "node_modules", d / "node_modules", symlinks=True)
    (d / "stryker.config.json").write_text(json.dumps({
        "testRunner": "vitest", "reporters": ["json"], "coverageAnalysis": "perTest", "tempDirName": ".stryker-tmp"}))


def node_cov(d):
    run(["npm", "exec", "--no", "--", "vitest", "run", "--coverage", "--coverage.include=src/feature.ts",
         "--coverage.reporter=json-summary"], d)
    return float(json.loads((d / "coverage" / "coverage-summary.json").read_text())["total"]["lines"]["pct"])


def node_mut(d):
    files = ",".join(new_files(d, r"^src/.*\.ts$"))
    secs, _, _ = timed(["npm", "exec", "--no", "--", "stryker", "run", "--mutate", files], d)
    rep = json.loads((d / "reports" / "mutation" / "mutation.json").read_text())
    st = [m["status"] for f in rep["files"].values() for m in f["mutants"]]
    return secs, dict(killed=st.count("Killed") + st.count("Timeout"), survived=st.count("Survived"),
                      nocov=st.count("NoCoverage"))


# ---------------- Go: gremlins ----------------
GO_SRC = """package poc

func Classify(n int) string {
\tif n < 0 {
\t\treturn "negative"
\t}
\tif n == 0 {
\t\treturn "zero"
\t}
\tif n < 10 {
\t\treturn "small"
\t}
\treturn "large"
}
"""
GO_LEGACY = """package poc

func LegacyTotal(values []int) int {
\ttotal := 0
\tfor _, v := range values {
\t\ttotal = total + v
\t}
\treturn total
}
"""


def go_build(fix, d, variant):
    new_repo(d)
    (d / "go.mod").write_text("module example.invalid/poc\n\ngo 1.26\n")
    (d / "existing.go").write_text(GO_LEGACY)
    (d / ".gitignore").write_text("coverage.out\n")
    commit(d, "base")
    (d / "feature.go").write_text(GO_SRC)
    t = ["package poc", "", 'import "testing"', ""]
    for i, (n, want) in enumerate(cases(variant)):
        t.append("func TestC%d(t *testing.T) {" % i)
        if want is None:
            t.append("\tClassify(%d)" % n)
        else:
            t.append('\tif got := Classify(%d); got != "%s" {\n\t\tt.Fatalf("got %%q", got)\n\t}' % (n, want))
        t += ["}", ""]
    (d / "feature_test.go").write_text("\n".join(t))
    commit(d, "feature")


def go_cov(d):
    run(["go", "test", "-coverprofile=coverage.out", "./..."], d)
    _, out = run(["go", "tool", "cover", "-func=coverage.out"], d)
    return float(re.search(r"feature\.go:\d+:\s+Classify\s+([\d.]+)%", out).group(1))


def go_mut(d, gremlins):
    secs, _, out = timed([str(gremlins), "unleash", "--diff", "HEAD~1"], d)
    m = re.search(r"Killed: (\d+), Lived: (\d+), Not covered: (\d+)", out)
    t = re.search(r"Timed out: (\d+)", out)
    return secs, dict(killed=int(m.group(1)) + int(t.group(1)), survived=int(m.group(2)), nocov=int(m.group(3)))


def main():
    repo, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    if out.exists() and any(out.iterdir()):
        sys.exit("%s is not empty" % out)
    fix = repo / "evals" / "fixtures"
    out.mkdir(parents=True, exist_ok=True)
    bin_dir, shared = out / "bin", out / "node-shared"
    p = subprocess.run(["go", "install", GREMLINS], cwd=out, capture_output=True, text=True,
                       env={**os.environ, "GOBIN": str(bin_dir)})
    if p.returncode:
        sys.exit(p.stderr)
    shared.mkdir()
    (shared / "package.json").write_text('{"name":"poc","version":"0.1.0","private":true,"type":"module"}\n')
    run(["npm", "install", "--save-dev", "--no-audit", "--no-fund", *NODE_DEPS], shared, check=True)

    langs = [
        ("Python, mutmut 3.9.0", "py", lambda d, v: py_build(fix, d, v), py_cov, py_mut),
        ("Node, Stryker 10.1.1", "node", lambda d, v: node_build(fix, d, v, shared), node_cov, node_mut),
        ("Go, gremlins 0.7.0", "go", lambda d, v: go_build(fix, d, v), go_cov,
         lambda d: go_mut(d, bin_dir / "gremlins")),
    ]
    results = []
    for name, prefix, build, cov, mut in langs:
        for v in VARIANTS:
            d = out / ("%s-%s" % (prefix, v))
            build(d, v)
            c = cov(d)
            runs = [mut(d) for _ in range(REPEATS)]
            counts = runs[-1][1]
            if any(r[1] != counts for r in runs):
                sys.exit("counts differ between runs: %s %s %s" % (name, v, runs))
            total = sum(counts.values())
            results.append(dict(lang=name, variant=v, coverage=c, total=total, **counts,
                                score=round(100 * counts["killed"] / total, 1),
                                secs=[round(r[0], 2) for r in runs],
                                median=round(statistics.median(r[0] for r in runs), 1)))
            print(json.dumps(results[-1]), flush=True)
    # The limit to new code: the same full repos without it also mutate the untested legacy function.
    _, g = run([str(bin_dir / "gremlins"), "unleash"], out / "go-full")
    run(["npm", "exec", "--no", "--", "stryker", "run"], out / "node-full")
    rep = json.loads((out / "node-full" / "reports" / "mutation" / "mutation.json").read_text())
    unlimited = {"go": re.search(r"Killed: \d+, Lived: \d+, Not covered: \d+", g).group(0),
                 "node": {f: len(v["mutants"]) for f, v in rep["files"].items()}}
    print("Without the limit:", json.dumps(unlimited))
    (out / "results.json").write_text(json.dumps({"runs": results, "unlimited": unlimited}, indent=1))
    print("\n| Language, tool | Tests | Line coverage | Mutants | Killed | Survived | Not covered | Score | Time |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in results:
        print("| %s | %s | %.0f%% | %d | %d | %d | %d | %.0f%% | %.1f s |" % (
            r["lang"], r["variant"], r["coverage"], r["total"], r["killed"], r["survived"], r["nocov"], r["score"],
            r["median"]))


if __name__ == "__main__":
    main()
