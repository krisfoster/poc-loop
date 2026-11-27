# Reviews: language constitutions spec

## R.1, draft 1 (2026-11-27, independent `reviewer` agent)

2 blockers, 10 major, 3 minor (numbered as the reviewer gave them). File-based findings 2 and 12 were confirmed by reading the files before draft 2. The reviewer confirmed that `time_check.py` ignores extra header fields and that the design carries no user paths into committed files.

| # | Severity | Finding | Handled in draft 2 |
|---|---|---|---|
| 1 | BLOCKER | A changed file missing from the report was `unmeasured`, so a Node PoC adding `vitest.config.ts` (never imported by tests, so never in the report) would fail its own Setup step | Config files excluded by default; a counted file missing from the report counts its non-blank, non-comment new lines as uncovered (`below`), not `unmeasured` |
| 2 | BLOCKER | Pins and readers not listed: the `poc-start` eval header regexes, the prereq contract test for `python3`, the registry tests and doc, the checker's known-tool list and probe, the layout rule on `<docs>/` paths, `PLUGIN_DIRS`, `WIRING` equal to the layout spec | New section 8 lists each; `python3` added to `poc-harden`'s guard; the gate names `<docs>/CONSTITUTION.md` |
| 3 | MAJOR | For an old PoC committed on the default branch, merge-base with it is `HEAD`, so the gate passes trivially | Base is the last commit before `Started:` (`git rev-list -1 --before`), printed and confirmed interactively |
| 4 | MAJOR | A rebased, reset or ambiguous base | Full sha recorded; checked with `cat-file -e` and `--is-ancestor`; `unmeasured (base not found)` otherwise |
| 5 | MAJOR | `git diff` output depends on user config (`mnemonicPrefix`, `noprefix`, color, quoted paths) | diff-cover's guards copied, plus `core.quotePath=false`, `--no-renames`; hunk forms handled and tested |
| 6 | MAJOR | Untracked `.venv/` or `node_modules/` after a fresh `git init` | Always excluded |
| 7 | MAJOR | Go block expansion counted blank and comment lines; only the root `go.mod` was mapped | Blank and comment lines skipped; nearest `go.mod` per package; the one-line block limit stated |
| 8 | MAJOR | No rule for LCOV `SF:` paths; a PoC in a subdirectory got `Language: none` | `Dir:` recorded; the report runs in it; relative `SF:` resolved against it, absolute ones kept inside the repo |
| 9 | MAJOR | `python3 -m pytest` probes the system Python, not the project's; `--cov` needs `pytest-cov` | Runner probe (`uv`, `poetry`, `.venv`, else `python3`) checking `pytest`, `pytest_cov` and `coverage`; open question 5 for other setups |
| 10 | MAJOR | `npx` assumes `--yes` without a TTY and downloads silently | `npm exec --no --`; Setup names `@vitest/coverage-v8`; a test forbids bare `npx` |
| 11 | MAJOR | `Language: none` blocking every non-supported PoC, with no end for a non-interactive run, goes beyond the decision | Draft default now skips and logs; left to the maintainer as open question 3 |
| 12 | MAJOR | The implementer's worktree has no gitignored `poc-spec/CONSTITUTION.md` | The brief carries the Tooling and Tests text inline |
| 13 | MINOR | No time limit on the test run | `timeout 600` where available; `unmeasured (tests timed out ...)` |
| 14 | MINOR | The override was logged only at the end, and not in the package; old PoCs lack the wiring sentence | `LOG.md` written at once; the packager mentions it; `poc-help` suggests the sentence |
| 15 | MINOR | Thin test globs; evals could not build "base, then new code" | Globs extended, Go generated-code marker; runner `then` field for a second layer; a sha grader |

Claims corrected: diff-cover does accept a sha and untracked files (the reason left is Go support and the Python 3.11 install); Jest's lcov reporter is on by default but coverage itself is off by default.
