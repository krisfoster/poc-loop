# Plan: language constitutions

Spec: `docs/constitutions/spec.md` (draft 3, no open questions). Reviews: `docs/constitutions/review.md`. Branch: `constitutions`.

Order: the measuring script first (everything else depends on it), then the checker, the constitution files, the skills, the eval support, then paid checks and an implementation review. Tests are written before the code in every phase. Each phase ends with `python3 -m unittest discover -s tests` passing, `typos` clean, no em dashes, and a commit. The mutation harness runs at the end of phases 3 to 5.

## Phase 1: `scripts/diff_coverage.py` (free). Done 2026-11-27, see `findings.md`

| ID | Task | Acceptance |
|---|---|---|
| 1.1 | `tests/test_diff_coverage.py` first (spec, Tests 1): scratch repos, LCOV and Go profiles, every diff and path case listed there | Fails: no script yet |
| 1.2 | The script per spec design 3: base checks, diff with the git-config guards, untracked files, the exclusion lists, the comment heuristic for files missing from the report, LCOV and Go readers, result line and exit codes | 1.1 passes; standard library only (a test checks imports); Python 3.9 syntax |
| 1.3 | Check it against real reports, not only hand-written ones: a scratch Python project run with `pytest-cov` (if installed) and a scratch Go module run with `go test -coverprofile` (if `go` is installed), both skipped with a message otherwise | The script's figure for each matches a hand count of the new lines |

## Phase 2: checker additions (free). Done 2026-11-27, see `findings.md`

| ID | Task | Acceptance |
|---|---|---|
| 2.1 | Tests first in `tests/test_check_prereqs.py`: `node`, `npm`, `go`, `golangci-lint`; `uv`; `python-test`, `ruff`, `mypy` through the runner probe (the `Runner:` field, fake `poetry` with `poetry.lock`, a `.venv`, else `uv run` as the default, and a missing `uv` reported with its install message); confirm `uv init`, `uv add --dev` and `uv run` against uv's docs; `prettier` and `eslint` through `npm exec --no --` in the PoC directory; a missing `pytest_cov` | Fail |
| 2.2 | `scripts/check-prereqs`: the new tools and probes, a `--dir <path>` option (the PoC directory, for the runner and `npm exec` probes), install messages for every new tool | 2.1 passes; `sh -n` and `shellcheck` clean; output still holds no path |
| 2.3 | `docs/prerequisites.md` rows for the new tools; its test | Passes |

## Phase 3: constitution files (free). Done 2026-11-27, see `findings.md`

| ID | Task | Acceptance |
|---|---|---|
| 3.1 | Contract tests first: fixed sections, `Prerequisites:` names only registry tools, `Report command`, `Report file`, `Format`, `Floor: 80%`, the Node file never says bare `npx`, `Setup` names `@vitest/coverage-v8` and `pytest-cov` | Fail |
| 3.2 | `constitutions/base.md`, `python.md`, `node.md`, `go.md` per spec designs 1 and 2 | 3.1 passes |
| 3.3 | `PLUGIN_DIRS` gains `constitutions`, with a test that the eval plugin copy has the files | Passes |

## Phase 4: skills and agents (free)

| ID | Task | Acceptance |
|---|---|---|
| 4.1 | Tests first: the new header fields in the `poc-start` template, `Dir` and `Language` detection rules, the `Base` rule, the copy to `<docs>/CONSTITUTION.md`, the wiring sentence (`WIRING` and `docs/layout/spec.md` updated together); the `poc-harden` gate step in both paths (quality checks, tests, coverage, `Next:` lines, the two override lines written at once, the old-PoC base rule, `Language: none` skip line); `poc-build`'s brief carrying the Tooling and Tests text; `poc-help`'s `Language` and wiring hint; `poc-harden`'s guard gaining `python3` | Fail |
| 4.2 | Edit `skills/poc-start`, `skills/poc-harden`, `skills/poc-build`, `skills/poc-help`, and `agents/packager.md` (mention a coverage or quality override in the README run notes) | 4.1 passes |
| 4.3 | Update the pins in spec section 8: the two `poc-start` eval header regexes, `tests/test_docs_layout.py` (`WIRING`, the `<docs>/` rule), `tests/test_prereqs_contract.py` (`SKILLS["poc-harden"]`, registry list), mutation rows that quote changed text | Full suite passes |
| 4.4 | Mutation rows (spec, Tests 4): gate removed, floor 0, missing file counted as covered, override not logged, base ignored, git-config guards dropped, a lint failure not blocking | Every row caught, control passes |

## Phase 5: eval support (free). Done 2026-11-27, see `findings.md`

| ID | Task | Acceptance |
|---|---|---|
| 5.1 | Runner: a `then` case field (a second fixture layer applied after the base commit, left uncommitted or committed), with tests on the fake `claude` | A case can have a base commit and new code on top |
| 5.2 | Fixtures and cases per spec, Evals: `poc-harden/coverage-ok`, `coverage-below`, `coverage-missing-file`, `coverage-old-poc`, `quality-fails` (a lint error blocks), `poc-start/records-language`; self-check entries for each | Self-checks pass (good result passes, a planted defect fails) |

## Phase 6: paid verification (smoke size until the terms are read). Done 2026-11-28, see `findings.md`, about $4.90 in all

| ID | Task | Est. cost |
|---|---|---|
| 6.1 | The six new cases, 2 runs each. `poc-harden` runs on Sonnet and calls `reviewer-lite` and the packager, so these are the expensive ones | about $6 to $9 |
| 6.2 | Every other stage case once, because `poc-start`, `poc-harden`, `poc-build` and `poc-help` change | about $2.50 |

The estimate for 6.1 rests on one measurement: the whole lean loop cost $1.38 on 2026-11-25 (`docs/measurements.md`); a harden run is part of that. The first runs replace the estimate with measured costs before the rest go ahead.

## Phase 7: review and release

| ID | Task |
|---|---|
| 7.1 | Independent `reviewer` on the implementation diff; findings recorded in `review.md` and handled |
| 7.2 | CHANGELOG (Unreleased), README, `docs/workflow.md` (the harden gate, the constitution at start), `docs/prerequisites.md` |
| 7.3 | Pre-push review for secrets and private data, then a PR, merge, tag and release on the user's yes |
