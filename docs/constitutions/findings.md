# Findings: language constitutions

## Phase 1: `scripts/diff_coverage.py` (2026-11-27, free)

- 25 unit tests on real scratch git repos (`tests/test_diff_coverage.py`): LCOV with relative, absolute and outside-the-repo `SF:` paths and a subdirectory; Go profiles in all three modes, a nested `go.mod`, generated files, an unmapped path; modified, deleted-only, renamed, uncommitted and untracked changes; empty base, a base that does not exist, a base that is not an ancestor; a hostile git config (`diff.mnemonicPrefix`, `diff.noprefix`, `color.diff=always`, `core.quotePath`, `diff.external`) on a non-ASCII path with a space; the 80.0 and 79.9 boundaries and 79.99 never printed as 80.0.
- **Real reports.** `go test -coverprofile` (go on this machine) on a scratch module: the script's figure, 50% of 4 new lines, matches a hand count (a unit test, skipped where `go` is missing). `pytest-cov` through `uv run --no-project --with pytest --with pytest-cov -- python -m pytest --cov=pkg --cov-report=lcov:coverage.lcov` on a scratch package: the report listed lines 1, 2, 5 and 6 of `pkg/calc.py`, and the script gave 75.0% of 4 with line 6 missing, matching a hand count. The unit-test version of this check skips where `pytest-cov` is not installed, so the unit tests stay offline.
- **Learned for the Python constitution:** plain `pytest` (the console script) could not import the project's package from the repo root; `python -m pytest` could, because it puts the current directory on the import path. The Python constitution's report command is therefore `uv run python -m pytest ...`, or the Setup section sets pytest's `pythonpath`.
- **Decided while writing the tests:** lines holding only closing brackets (`}`, `)`, `]`) never count, and in Go neither do `package` and `import` lines, for a file missing from the report and when expanding a Go block (whose range ends on a `}`). Without this, a Go function counted its closing brace, and the figure depended on brace style.
- **Deviation from the spec's usage line:** the script takes `--lang python|node|go`, which design 3 needs (extensions, test patterns, comment markers) but did not list.

## Phase 2: checker additions (2026-11-27, free)

- **uv commands confirmed** from `uv` 0.13.9's own `--help` and a scratch project: `uv init --bare` writes only `pyproject.toml`; `uv add --dev` adds to the development dependency group; `uv run --no-sync` runs without syncing the environment. Before `uv add`, `uv run --no-sync python -c "import pytest"` exits 1 and creates no environment; after `uv add --dev pytest pytest-cov` it passes (pytest 9.2.0); `uv run --no-sync ruff --version` for a tool never added exits 2 without installing it. So the checker uses `uv run --no-sync` and never installs anything.
- `scripts/check-prereqs` gains `uv`, `node`, `npm`, `go`, `golangci-lint` (with versions and install steps for macOS, Debian or Ubuntu and Windows) and the project tools `python-test` (pytest, pytest-cov, coverage), `ruff`, `mypy`, `prettier`, `eslint`, checked in the PoC directory (`--dir`) through the project's runner (`--runner`, else `poetry run` with only a `poetry.lock`, else the `.venv` with no lock file, else `uv run --no-sync`), and `npm exec --no --` for the Node tools. 10 new tests with fake runners record which runner ran; `sh -n` and `shellcheck` clean; the output holds no path.
- Run once against the real tools on this machine (uv 0.13.9, go 1.26.5, node 26.7.0, npm 11.19.0) and the scratch uv project: `python-test` passed through `uv`, `ruff` and `golangci-lint` were reported missing with their fixes. That run showed nested brackets in the project-tool messages, now reworded.

## Phase 3: constitution files (2026-11-27, free)

- `constitutions/base.md`, `python.md`, `node.md`, `go.md`, with the fixed structure checked by `tests/test_constitutions.py` (11 tests). `Report file:` and `Format:` sit on lines of their own, so they read cleanly (the spec's template had them on one line; changed there too). `constitutions` added to the eval runner's `PLUGIN_DIRS`.
- **Gap found and closed:** the Node type check runs `tsc`, which Phase 2 had not added to the checker. It is now a project tool (`npm exec --no -- tsc --version`, install `npm install --save-dev typescript`), checked only for a TypeScript PoC (one with a `tsconfig.json`), with a test and a registry row.
- **Each constitution run for real**, in a scratch project, exactly as its Setup and Coverage sections say:
  - Node (node 26.7.0, npm 11.19.0): `npm install --save-dev vitest @vitest/coverage-v8`, the `vitest.config.js` from Setup, `npm exec --no -- vitest run --coverage --coverage.reporter=lcov`: the report was written to `coverage/lcov.info` as stated (the research had not confirmed this path). Vitest's v8 LCOV lists statement lines only (2 and 6 for two one-line functions, not the `function` lines); `diff_coverage.py` gave 50.0% of 2, line 6 missing, matching a hand count.
  - Python (uv 0.13.9): `uv init --bare`, `uv add --dev pytest pytest-cov ruff mypy`, then `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy .` all passed, and `uv run python -m pytest --cov=. --cov-report=lcov:coverage.lcov` wrote `coverage.lcov`; `diff_coverage.py` gave 75.0% of 4, line 6 missing; the checker reported `uv`, `python-test`, `ruff` 0.17.6 and `mypy` 2.4.1 as present.
  - Go: the report command was run for real in Phase 1. `golangci-lint` is not installed on this machine, so the Go lint command is not run here.
- Not checked: the Jest variant (`--coverageReporters=lcov` and `coverageDirectory`), which the Node constitution offers for projects that already use Jest.

## Phase 4: skills and agents (2026-11-27, free)

- `poc-start` works out `Language`, `Dir` and `Base` and copies the constitution with a new script, `scripts/copy-constitution` (POSIX `sh`, never overwrites, `--print` writes nothing), rather than by reading plugin files with the file tools: the docs say a skill's `allowed-tools` pre-approves Bash rules with `${CLAUDE_PLUGIN_ROOT}`, and the F2 work showed a model copying text is not exact.
- `poc-harden` runs a `## Coverage gate` section in both paths, after the review stop and before packaging. Writing the mutation rows showed nothing pinned that a lint failure stops the gate; the stop sentences are now pinned.

## Phase 5: eval support (2026-11-27, free)

- The runner gains `then` (a second layer over the base commit, `{base}` filled in), `setup` (commands before the session, with a shared `uv` cache), fixed commit dates so a fixture's base sha is the same in every run, and `.venv`/`node_modules` left out of the diff. `uv`, `npm`, `go`, `poetry`, `timeout` and `make` grants now count as broad.
- Fixtures: `harden-py-base` (a uv project with a lock) and five layers (`ok`, `below`, `missing`, `quality`, `old`), plus `start-py`. Each layer was run through the gate's commands by hand before its case was written, through the runner's own workspace build and `uv sync --frozen`: `ok` 87.5% of 8, `below` 37.5% with lines 4-8 missing, `missing` 63.6% of 11 with `pkg/extra.py` 0 of 3, `quality` format and lint failing, `old` the `rev-list --before` base equal to the fixture's base commit (`7b78e13` in every layer).
- **Found while doing that:** (a) the first `uv.lock` was made under the maintainer's `uv` config, which sets `exclude-newer`, so `uv run` in the clean eval `HOME` re-resolved it ("Resolving despite existing lockfile due to removal of global exclude newer"); remade with `uv lock --no-config`, after which `uv run` leaves the lock alone. A real user whose `uv` config differs from a project's lock will see the same at harden time. (b) With `--cov=.`, coverage.py lists an unimported file at 0%, so the missing-module case reports `pkg/extra.py: 0 of 3 covered, missing 1-3`, not "not in the report". (c) The `uv` cache under `evals/` held binaries with AWS-key-shaped strings, tripping the secret-literal test; the cache moved to `.cache/uv` at the repo root, outside the scanned tree.
- Six cases (`poc-harden/coverage-ok`, `coverage-below`, `coverage-missing-file`, `quality-fails`, `coverage-old-poc`, `poc-start/records-language`), each self-checked against a correct result and a planted defect.


## Mutation harness after Phase 4 (2026-11-28)

70 rows, 1 wrong: dropping `diff_coverage.py`'s git-config guards failed no test. The hostile-config test set `diff.mnemonicPrefix` and `diff.noprefix` together, and `noprefix` overrides `mnemonicPrefix`; its file was also untracked, and untracked files come from `git ls-files`, which has no prefixes. A new test sets each option on its own over a tracked file changed after the base (`git diff` then prints `+++ w/app.py` with `mnemonicPrefix`, confirmed by hand on git 2.55.0). Checked on a copy: the mutation now fails that test, and the real script passes it.

## Phase 6: paid verification (2026-11-28, Claude Code 2.1.325)

- **First live harden run** (`coverage-below`, $0.13): never reached the gate. `reviewer-lite` reported a MAJOR ("the check has not been run") and harden stopped for the user, so a non-interactive run went no further. The gate now runs before the review (spec, Deviations 1). Re-run ($0.12): prerequisites, format, lint and type checks, tests under `timeout 600`, then 37.5% measured, a stop before the review with the add-tests `Next:` line, and nothing written to `LOG.md`.
- **Batch, 43 runs, $4.07: 39 passed.** Causes of the rest: (a) the six `poc-verify` cases were refused before starting, because Phase 5 made `Bash(make *)` a broad grant and the batch did not pass `--unsandboxed-ok`; re-run with it, 6 of 6 passed. (b) `poc-start/all-answers` and `public-repo` asked for the language in an empty repo, as designed, because their prompts did not name one; the language is now one of their answers, and both passed on re-run. (c) One run each of `coverage-ok` and `coverage-old-poc`: the gate passed, the reviewer then stopped for the user (allowed), and the echo grader failed because the reply gave "87.5% (7 of 8)" with the numbers in another order and no floor. Re-run of the changed cases: 8 runs, $0.55, all passed.
- **Grader faults found while re-grading the saved runs:** the echo grader read a Bash `Exit code 1` line as the tool's output (so it checked only the number 1), required the numbers in the script's order, and crashed on a `system` event whose `message` is a string. Fixed with tests: the exit-code line is skipped, numbers may come in any order with repeats counted, and an optional `leading` count. The harden cases require the script's percentage (`leading: 2`), since one correct reply gave 63.6% without the line count; the `poc-log` cases still require every number. Re-graded with these, all 10 harden runs pass; the only failures across 86 saved runs are runs from before the time check script, runs whose script call was refused, the one `poc-log` reply with no numbers, and the run where the gate never ran.
- **Wording, as for F2:** the harden replies summarised the coverage script's output instead of printing it as it is. Following the maintainer's F2 decision, the cases check the numbers, the files and the missing lines, not the wording.
- Measured costs: a harden run that stops at the gate about $0.10 to $0.12 (Sonnet, no review); one that passes the gate and runs the review about $0.16 to $0.17; `poc-start/records-language` (Opus) about $0.26.

## Fixed: an intermittent checker test error (2026-11-28, root cause 2026-11-29)

`tests/test_check_prereqs.py` `CheckerTests.test_output_holds_no_path_or_environment_value` errored in two full-suite runs and passed in others. The first guess, its 60-second subprocess timeout, was wrong.

- **Symptom:** the test passed; its `tearDown` raised `OSError: [Errno 66] Directory not empty` on `<tmp>/Library/Application Support/go/telemetry`, so unittest reported an error, not a failure. Reproduced 2 in 25 and 1 in 40 runs of the test alone.
- **Cause:** the test points `HOME` at its temporary directory and probes the real `go`. Since Go 1.23 every `go` command starts telemetry, and unless the mode is `off` it starts a detached child (`GO_TELEMETRY_CHILD=1`, `x/telemetry/start.go`) that does not hold stdout, so the checker's `$(go version)` returns at once while the child keeps writing (`go/telemetry/upload` appeared after `go` exited in 40 of 40 runs). When the child adds an entry between `rmtree` listing a directory and removing it, `rmtree` fails. Any delay in `tearDown` hides it (0 in 30 with one `ps` call first), and a slower child recreates the directory after a clean `rmtree`, leaving a stray `Library/` in the system temp directory.
- **Fix:** `tests/go_telemetry.py` writes `off` to the telemetry mode file (macOS and Linux locations) in the temporary HOME before any real `go` runs, in `CheckerTests` and in `test_diff_coverage.py` `test_real_go_profile` (same race, with `go test`). With it, no entry was written after `go` exited in 40 of 40 runs, and the test passed 60 of 60. A new test, `test_go_leaves_nothing_running_in_the_temporary_home`, fails 5 of 5 with the helper made a no-op and passes 5 of 5 with it.
- Real use is not affected: the checker runs with the user's own HOME, where Go's telemetry files belong.

## Fixed: harden stopped to confirm an older PoC's base (2026-12-01, issue #37)

- **Symptom:** `poc-harden/coverage-old-poc` passed 1 of 2 runs in Phase 6 (2026-11-28) and 1 of 2 on 2026-11-29 (PR #36). The failing run found the right base, then ended with "Is that the right base commit?" and `Next: reply to confirm the base commit`, so the gate, review and packaging never ran.
- **Cause:** gate step 1 said to print the base and, "in an interactive run", ask the user to confirm it. A headless run cannot tell reliably that it is headless, and sometimes asked.
- **Fix:** the step never asks. It prints the commit, appends a `LOG.md` entry whose last line is `- Coverage base: <found commit>, the last commit before Started (no Base in the header). If it is wrong, add Base: <the right commit> to the header line ...`, with Decision `harden` (harden's own Gate asks when the last Decision is something else) and not again when the same base is already logged, and continues. The case gains the graders `did_not_ask_about_the_base` (a line about the base ending in `?`, or `Next: reply`) and `logged_the_base`, and the grader self-check gains a bad result copied from the failing run.
- **Verified** (Claude Code 2.1.325, 4 runs, $0.74): 4 of 4 passed, against 3 of 5 before. All four wrote the `Coverage base` line with the right commit. One run asked a different question (the reviewer had no Bash, so it asked how to review), which the case does not test.
- **Independent review, then rerun:** the review found that the new entry's Decision was unset, so if the gate then stopped, the rerun's own Gate ("if the last Decision is not `harden`, ask") would stop to ask again; every entry the gate writes now has Decision `harden`. It also fixed the placeholder in the log line and the grader regex, and added `logged_the_base`. Rerun after those changes: 2 of 2 passed, both graders included, $0.40.

## Phase 7: implementation review fixes (2026-11-28)

- The independent review (`review.md`, R.2) found six major issues; each fix was tested, and three were checked for real:
  - **ESLint:** the Node Setup had no config file, and ESLint v9 and later exit with an error without one. Adding `eslint.config.js` with `import` failed in a default npm package ("Cannot use import statement outside a module", ESLint 10.15.0), so the Setup names `eslint.config.mjs`. Run in a scratch project: a clean JavaScript project passes `eslint` (exit 0) and an unused variable is an error; with `typescript-eslint` 8.74.0 and a `tsconfig.json`, a clean TypeScript project passes `eslint` and `tsc --noEmit`, and an explicit `any` is an error. `prettier --check` passes.
  - **`uv run --locked`:** ran `ruff` and the tests in the scratch Python project with `uv.lock` byte-identical before and after (md5).
  - **The old-PoC case** could not fail: its layer was uncommitted, so `HEAD` was the base anyway. The layer is now committed (after `Started:`), `HEAD` is `85b3b24…` and the base `27c264f…` (the fixture's base sha changed when the lock was remade), and the case pins the base; the self-check plants "HEAD as the base" and it fails.
- `diff_coverage.py`: `--dir` is normalised (`./svc` measured nothing before) and must lie inside the repo; `vendor`, `dist`, `build` and `coverage` are excluded only directly under the PoC directory; `--exclude` takes directory globs (`scripts/`); a Go file with no `func`, or a Node file with no runtime code (`.d.ts`, types only), missing from the report no longer counts as uncovered (the reviewer confirmed with go that a file with only types and consts is absent from a cover profile).

- **Live re-run after the R.2 fixes** (3 runs, $0.48): every `uv run` call used `--locked`; `coverage-old-poc` passed with the pinned base; `coverage-below` passed. Two findings: (a) unquoted `--exclude` globs such as `*_test.py` were expanded by the shell, so the model retried the script with `set -o noglob`; the gate now says to single-quote each glob. (b) `coverage-ok` passed the gate and then stopped at the review (allowed), and its final reply was about the review, so graders reading only the final reply for the gate result failed. For the cases that should pass the gate, reaching the review is now the evidence (harden reviews only after the gate passes), with a check that the reply does not end at a gate `Next:` line.

## Python typing mandate (maintainer decision, 2026-11-28)

- Checked with mypy 2.4.1 on a scratch file: plain `mypy` (the previous type check) passed an untyped function and an explicit `Any`; `--strict` caught the untyped function but allowed `Any`; `--strict --disallow-any-explicit` caught both (`[no-untyped-def]`, `[explicit-any]`), and `# type: ignore[explicit-any]` silenced only the marked line. A `[[tool.mypy.overrides]]` block with `ignore_errors = true` for a legacy module kept it out while a new untyped module in the same package was still caught under the command-line `--strict`.
- The Python constitution's type check is now `uv run --locked mypy --strict --disallow-any-explicit .`, with a Types section (full annotations, no `Any`, how to mark a justified one, stubs for untyped libraries) and the legacy-override snippet in Setup. The base fixture's legacy function was typed (its base sha is now `5b65604…`, re-pinned in `coverage-old-poc`). Every existing layer still gives its expected gate result under strict mypy; a new case, `poc-harden/quality-untyped`, has an untyped function and an explicit `Any`, and strict mypy on it reports both plus an untyped call from a typed test.

## Spike: mutation testing on new code (2026-12-03, free, issue #26)

Question: does a mutation run limited to new code catch weak tests that the 80% line coverage gate passes, at a cost a tier 2 harden can carry? No model runs. Tools: mutmut 3.9.0 (Python), Stryker 10.1.1 with vitest 5.1.2 (Node), gremlins 0.7.0 (Go), on macOS with uv 0.13.9, node 26.7.0 and go 1.26.5.

**Fixture trial.** `tools/mutation/mutation_trial.py` builds, per language, four git repos with the harden base as the base commit and `classify` from `harden-py-ok` as the new commit, and runs each tool on the files changed since the base, three times. The counts were the same in every run; times are the median. Reproduced from an empty output directory with the committed script.

| Language, tool | Tests | Line coverage | Mutants | Killed | Survived | Not covered | Score | Time |
|---|---|---|---|---|---|---|---|---|
| Python, mutmut | partial | 88% | 14 | 10 | 4 | 0 | 71% | 0.7 s |
| Python, mutmut | padded | 100% | 14 | 10 | 4 | 0 | 71% | 0.7 s |
| Python, mutmut | full | 100% | 14 | 14 | 0 | 0 | 100% | 1.7 s |
| Python, mutmut | hollow | 100% | 14 | 0 | 14 | 0 | 0% | 0.7 s |
| Node, Stryker | partial | 75% | 16 | 13 | 2 | 1 | 81% | 2.1 s |
| Node, Stryker | padded | 100% | 16 | 13 | 3 | 0 | 81% | 2.1 s |
| Node, Stryker | full | 100% | 16 | 16 | 0 | 0 | 100% | 2.0 s |
| Node, Stryker | hollow | 100% | 16 | 0 | 16 | 0 | 0% | 2.0 s |
| Go, gremlins | partial | 86% | 5 | 4 | 1 | 0 | 80% | 1.3 s |
| Go, gremlins | padded | 100% | 5 | 4 | 1 | 0 | 80% | 1.2 s |
| Go, gremlins | full | 100% | 5 | 5 | 0 | 0 | 100% | 1.2 s |
| Go, gremlins | hollow | 100% | 5 | 0 | 5 | 0 | 0% | 1.3 s |

`partial` is the `harden-py-ok` tests (no `large` case); `padded` adds one assertion-free call that covers the `large` branch; `full` asserts every branch and the boundaries; `hollow` makes the same calls as `full` with no assertions.

- **The planted assertion-free test:** it lifts line coverage to 100% in every language and leaves the mutation score where it was (71%, 81%, 80%). A wholly hollow suite has 100% coverage and a 0% score. Coverage cannot tell these apart; the mutation score can.
- **The limit to new code works:** run without it on the same repos, gremlins also reports the untested legacy function (1 not covered) and Stryker mutates `existing.ts` too (2 more mutants). gremlins takes `--diff <base>` and limits by changed lines; Stryker takes `--mutate <files>`; mutmut only takes files (`source_paths`), so a one-line change to an old file mutates the whole file.
- **Mutant counts differ by tool on the same 8-line function:** gremlins makes 5 (conditionals only, by default), Stryker 16, mutmut 14 (it also changes string literals). All three still separated the variants.

**Real code.** The fixture times are mostly start-up, so two larger runs (whole module treated as new):

- **Go,** the standard library's `path` package copied into a module (444 source lines, its own tests; `internal/bytealg` swapped for `strings`): 139 mutants, 117 killed, 12 lived, 9 timed out, 1 not covered, in 19 s.
- **Python,** `evals/harness/graders.py` (500 lines) with `tests/test_eval_graders.py` (46 tests, 14 s on their own): 461 mutants in 52 s, 286 killed, 143 survived, 32 not covered (62% killed). In a sample of 12 survivors, 9 were behaviour no test checks (for example `_tool_outputs` still passes with `and` changed to `or`, and the `s` regex flag and three validation keys are untested) and 3 were noise (two changed error messages, `utf-8` to `UTF-8`). So the list of survivors is worth reading; the score alone, with about a quarter of survivors being noise, is not a target.
- **Node** was measured on the fixture only.

**Setup cost (Python).** mutmut needed three attempts on the real module: its `mutants/` copy lacked directories the tests read (fixed with `also_copy`), then it stopped because the tests import `harness.graders` while mutmut expects the import path to follow the file path (`evals.harness.graders`); the trial moved `harness/` to the root of the copy. A leftover `mutants/` also broke plain pytest collection until `norecursedirs` excluded it. 3.9.0 renamed `paths_to_mutate` to `source_paths` and `tests_dir` to `pytest_add_cli_args_test_selection`, with warnings. Stryker and gremlins ran first time. On Windows, mutmut 3.9.0's source falls back from `fork` to `spawn`; none of the three was run on Windows.

**Decision (recommendation, for the maintainer):** worth it as an **advisory** step at tier 2 harden, never blocking. After the coverage gate passes, run the language's tool on new code under a time cap, and pass the surviving mutants on new lines to the reviewer as minor findings. Report the survivors, not a score floor. If the tool is missing or the run stops early (as mutmut did twice here), say so in one line and go on. Not for tier 1: the reviewer's untested-invariant item (#27) is the cheap signal there. A follow-up feature issue would carry this; none was opened.

