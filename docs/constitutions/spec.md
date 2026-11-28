# Spec: language constitutions, with 80% coverage of new code

Status: draft 3, 2026-11-27: draft 2 (after the independent review R.1, `docs/constitutions/review.md`) with the maintainer's answers to every open question. Ready for the plan. Branch: `constitutions`, off `main` at `a308ca4` (0.4.0).

Maintainer decisions (2026-11-27): every PoC in a supported language follows a standard constitution that names its tooling and its unit test expectation. Coverage floor: **80% line coverage for tier 1 and tier 2**, measured on **new or changed code** for both tiers. At `/spike-loop:poc-harden` a PoC below the floor is **blocked**; the user can proceed only by saying so explicitly, and the override is recorded in `LOG.md`. Tier 0 writes no files and has no requirement. In the maintainer's words, the 80% requirement "produces more stable results". Later the same day: the tool defaults are `mypy`, `eslint` with `prettier`, and `gofmt -l`; **format, lint and type-check failures block too**, with the same explicit, logged override; a PoC in a language with no constitution **skips the gate and logs it**; tier 1 uses the same rule as tier 2. **Python PoCs use `uv` by default** for the environment, the dependencies and running every tool. On 2026-11-28: **Python code is fully typed** (every function and method, tests included) and **avoids `Any`**: the type check is `mypy --strict --disallow-any-explicit`, and a justified `Any` at a third-party boundary is marked `# type: ignore[explicit-any]` with a reason.

How to read the evidence. **(docs)** marks a claim read from a tool's own documentation, source or package registry on 2026-11-27 (by a researcher agent and checked again by the reviewer; fetches were summarised, so quotes are secondhand), **(read)** a claim from the plugin files, **(not stated)** a tool choice the docs consulted did not settle, offered as a default for the maintainer to confirm. Everything else is design.

## Problem

1. **Nothing says how a PoC's code should be built or tested.** `poc-start` writes `POC.md`, `LOG.md` and a `verify.sh` stub (**read**). `verify.sh` runs the success check, which is one observable result, not unit tests.
2. **No coverage is measured anywhere.** `poc-harden`'s final gate runs `./verify.sh`, `gitleaks` and `typos` (**read**). A PoC can be hardened and handed over with no tests.
3. **The full path's "constitution audit" is language-free:** secrets, `.gitignore`, `.env.example`, a committed `.env` (**read**, `skills/poc-harden/SKILL.md`).

## Goals

1. A PoC in Python, Node/TypeScript or Go gets a constitution at `poc-start`: its formatter, linter, type checker, test runner, and the command that writes a coverage report.
2. The coverage of new or changed code is measured by the plugin, the same way for all three languages, against the commit the PoC started from.
3. `poc-harden` blocks a PoC whose new code is below 80% covered, or whose coverage cannot be measured, and names the shortfall. The user may proceed only by an explicit override, written to `LOG.md` at once.
4. Every session working on the PoC, including a `poc-build` implementer in a worktree, knows the constitution, so tests are written while building.
5. The tools a constitution needs are prerequisites in the 0.4.0 sense: recorded, checked, and explained with an install message.
6. Old PoCs (started before this change) keep working, with a base that does not make the gate pass trivially.

## Non-goals

- Languages beyond Python, Node/TypeScript and Go (see design 5 for `Language: none`).
- Branch coverage. Line coverage only: the Go profile records statement blocks and has no branch data (**docs**, `golang.org/x/tools/cover`), and one rule should hold for all three.
- Judging test quality. Coverage measures lines run, not checks made.
- Monorepos and several languages in one PoC: one language, in one directory, per PoC.
- Tier 3, and changing what `verify.sh` does.

## Design

### 1. Where constitutions live

A new plugin directory, `constitutions/`: `python.md`, `node.md`, `go.md`, and `base.md` for the language-free rules the full path already audits. The eval runner's `PLUGIN_DIRS` (`evals/harness/runner.py:29`) gains `constitutions` (the same gap 0.4.0 found for `scripts/`).

Each language file has fixed sections, checked by a test:

```
# Constitution: <Language>
Applies to: <marker files>
Prerequisites: <tool> <tool> ...           (names in scripts/check-prereqs)
## Tooling
| Job | Tool | Command |                    (format check, lint, type check, test)
## Tests
<where tests live, what must be tested first: the success check's logic>
## Coverage
Report command: `<command, run in the PoC directory>`
Report file: `<path relative to the PoC directory>`
Format: lcov | gocover
Excluded: <globs that are never counted>
Floor: 80% of new or changed lines
## Setup
<the minimal config to add, as a code block, naming the packages>
```

### 2. Tooling per language

| Job | Python | Node/TypeScript | Go |
|---|---|---|---|
| Runner | `uv run` by default (maintainer decision); an existing project keeps its own (`poetry run`, `.venv/bin/python`), and `Runner:` overrides (see design 7) | `npm exec --no --` (never bare `npx`, which assumes `--yes` when stdin is not a TTY and downloads silently, **docs**, npm-exec v11) | `go` |
| Format check | `ruff format --check` (**docs**) | `prettier --check .` (**not stated**: prettier vs biome) | `gofmt -l .` prints nothing (**not stated**) |
| Lint | `ruff check` (**docs**) | `eslint .` (**not stated** that flat config is the default) | `go vet ./...`, `golangci-lint run` (**docs**, v2.15.0) |
| Type check | `mypy` (**not stated**: mypy vs pyright) | `tsc --noEmit` for TypeScript (**not stated**) | the compiler |
| Tests and report | `pytest --cov --cov-report=lcov:coverage.lcov` (the `--cov` flags come from the `pytest-cov` plugin, **docs**, pytest-cov 7.1.0; LCOV output in coverage.py since 6.3, **docs**) | `vitest run --coverage --coverage.reporter=lcov` with `@vitest/coverage-v8` (lcov is not a default reporter, **docs**, vitest 5.1.2); for Jest, `--coverage` (coverage is off by default and the output directory must be set, **docs**, Jest 30.5) | `go test -coverprofile=coverage.out ./...` |
| Report format | LCOV | LCOV | Go cover profile |

The **not stated** rows were not settled by the docs consulted; the maintainer chose them (2026-11-27).

### 3. Measuring coverage of new code: `scripts/diff_coverage.py`

Standard library only, Python 3.9+. Usage: `python3 diff_coverage.py --root <repo root> --dir <PoC directory, relative> --base <full sha | empty> --report <path, relative to the PoC directory> --format lcov|gocover --lang python|node|go --floor 80 [--exclude <glob>...]` (`--lang` added in the build, `findings.md`).

- **New or changed lines.** `git -c diff.mnemonicPrefix=false -c diff.noprefix=false -c core.quotePath=false diff --no-color --no-ext-diff --no-renames -U0 <base> -- <dir>` against the working tree, the flags diff-cover uses to be safe from a user's git config (**docs**, diff_cover `git_diff.py`), plus `core.quotePath=false`. Renames count as a delete and an add, so a moved file's lines are new. Hunk headers `@@ -a,b +c,d @@`, `+c,0` (deletion only, no new lines) and `+c` (one line) are all handled. Untracked files that are not ignored (`git ls-files --others --exclude-standard -z`) count in full.
- **The base is checked first:** `git cat-file -e <base>^{commit}` and `git merge-base --is-ancestor <base> HEAD`. A base that no longer exists, or is no longer an ancestor (after a rebase or reset), gives `unmeasured (base not found)` with the reason, never a silent fallback.
- **Which files count:** source files of the constitution's language (by extension: `.py`; `.ts .tsx .js .jsx .mjs .cjs`; `.go`) under `<dir>`, minus:
  - always: `.venv/ venv/ node_modules/ vendor/ dist/ build/ coverage/ poc-spec/` (an untracked `node_modules/` after a fresh `git init` would otherwise count thousands of files);
  - tests: `test_*.py`, `*_test.py`, `tests/`, `conftest.py`; `*.test.*`, `*.spec.*`, `__tests__/`; `*_test.go`;
  - config files: `*.config.*`, `noxfile.py`, `setup.py`;
  - generated Go files (a first line matching `// Code generated ... DO NOT EDIT.`);
  - the constitution's `Excluded:` globs and `--exclude`.
- **A counted file missing from the report** (it was never imported by a test: vitest reports only "files that were imported during test run", **docs**) is not unmeasured: its new lines that are not blank and not comments count as **uncovered**. Comment lines are found by the language's line-comment and block-comment markers, a heuristic stated as such. So a new module with no tests lowers the figure instead of blocking with a configuration message.
- **LCOV:** `SF:<path>` starts a file, `DA:<line>,<hits>[,<checksum>]`, `end_of_record` (**docs**, lcov 2.6.0 geninfo). `SF:` paths may be relative (coverage.py makes them relative to where it ran, and leaves files outside that absolute, **docs**, `coverage/files.py`) or absolute (geninfo, **docs**). Relative paths are resolved against `<dir>`, where the report command ran; absolute paths must lie inside the repo root or are ignored. Any non-zero hit count is covered.
- **Go profile:** first line `mode: set|count|atomic`, then `file:startLine.startCol,endLine.endCol numStmt count` (**docs**, `cover/profile.go`). The file part is mapped to a repo path through the nearest `go.mod` at or above each package directory (its `module` line), so nested modules and `go.work` layouts map correctly; an unmapped path is reported. Each block is expanded to its line range, leaving out blank and comment lines. A line covered by any block with a non-zero count is covered. Known limit: a block whose body is on the same line as an executed statement (`if x { return }`) is counted at line granularity, so one line may read as covered when part of it did not run.
- **Output:** a result line, then up to ten files with the most uncovered new lines, with line ranges, all paths relative to the root:
  ```
  coverage: 74.1% of 212 new lines covered (floor 80%): below
  service/app/handler.py: 31 of 60 covered, missing 40-52, 88
  service/app/new_module.py: 0 of 22 covered (not in the report)
  ```
  Results: `ok`, `below`, `none` (no new executable lines: passes), `unmeasured (<reason>)` (no report, an unreadable report, base not found). Exit 0 for `ok` and `none`, 1 for `below` and `unmeasured`, 2 for a usage error. Nothing is written.
- **Why not `diff-cover`:** it supports `--fail-under`, staged and unstaged changes, untracked files with `--include-untracked`, and a sha as `--compare-branch` (**docs**, `git_diff.py`, 11.0.5). It does not read a Go profile, and it needs Python 3.11 or later (**docs**), an extra install for every user. Its git-config guards are copied.

### 4. What `poc-start` records

- **PoC directory:** the repo root by default, or the subdirectory where the marker file is found (one level of search, for a PoC in `service/`). Recorded as `Dir: .` or `Dir: service`.
- **Language:** from marker files in that directory (`pyproject.toml`, `setup.py`, `requirements.txt`; `package.json`; `go.mod`). One match is used. Several, or none in an empty repo, means the arguments must say, or the skill asks once. In a non-interactive run with none known, `Language: none` is recorded and the user is told how to change it.
- **Base:** the full sha of `HEAD` when the PoC starts, or `empty` when the repo has no commits (git's empty tree, so all code is new).
- All three go at the end of the `POC.md` header line: `... | Repo visibility: <private or public> | Language: <python, node, go or none> | Dir: <. or path> | Base: <full sha or empty>`. `time_check.py` reads fields by name and is unaffected (**read**, `STARTED_RE` and `TIMEBOX_RE`, confirmed by the reviewer).
- **Constitution copy:** `base.md` and the language file are copied to `<docs>/CONSTITUTION.md` (in the older root layout, `CONSTITUTION.md` at the root), first line naming the plugin version. A copy, not a pointer, so the PoC carries the rules it was built under.
- **Wiring:** the `CLAUDE.md` section gains, on the same line, "Follow `poc-spec/CONSTITUTION.md`: use its tooling and write unit tests as you build, because `/spike-loop:poc-harden` blocks below 80% coverage of new code." `WIRING` in `tests/test_docs_layout.py` must still equal the text in `docs/layout/spec.md`, so both change together.
- No installs and no test config: the constitution's Setup section says what to add. For Python that is `uv init` when there is no `pyproject.toml`, then `uv add --dev pytest pytest-cov ruff mypy`; the commands in design 2 run as `uv run <tool>`. (The `uv` commands are to be checked against uv's docs in plan 2.1, not yet done.)

### 5. The gate in `poc-harden`

A new step, **Coverage gate**, in both paths, before the review and so before packaging (moved there in the build, see Deviations):

1. Read `Language`, `Dir` and `Base` from the header line and the constitution from `<docs>/CONSTITUTION.md`, or the plugin's file for the language if the copy is missing.
2. Run the prerequisite check for the constitution's `Prerequisites:` tools (design 7).
3. Run the constitution's report command once in `<dir>`, under a time limit (`timeout 600` where available, else the Bash tool's own limit). A timeout gives `unmeasured (tests timed out after 600 s)`. Failing tests fail the gate; at most 20 lines of output are shown. The command uses the network only as the project's own test setup does; the constitution says so.
4. Run `diff_coverage.py`.
5. `ok` or `none`: say so and continue. `below` or `unmeasured`: print the result and file lines, stop, and end with `Next: add tests until new code is at least 80% covered, then /spike-loop:poc-harden again`. Proceed only on an explicit "proceed below the floor" from the user; then **append a `LOG.md` entry at once** (`- Coverage override: <result line>, accepted by the user`), before packaging, so it survives an interrupted run, and tell the packager so the README's run notes say coverage was below the floor.
6. A non-interactive run cannot give an override, so it stops.

**Format, lint and type check** run once in the same step, before the tests. Any failure stops the gate like coverage does: the failing output (at most 20 lines per tool), `Next: fix the format, lint or type errors, then /spike-loop:poc-harden again`, and proceeding only on an explicit override, logged at once as `- Quality override: <tool>: <first error line>, accepted by the user`. One override covers the failures shown; a later harden checks again.

**Older PoCs** (no `Base:`): the base is `git rev-list -1 --before="<Started: date and time>" HEAD`, the last commit before the PoC started, which is right whether or not the work was pushed to the default branch. The gate prints which commit it used and, in an interactive run, asks the user to confirm it. No `Started:` time: the start of that day. No commit before it: `empty`. No `Dir:`: `.`, or the one subdirectory with a marker file.

**`Language: none`** (maintainer decision): the gate is skipped with one line in the reply and a `LOG.md` line (`- Coverage: not measured, no constitution for this language`).

### 6. Other commands

- `poc-build`: the implementer's worktree holds only committed files (**read**, `skills/poc-build/SKILL.md`), and `poc-spec/` is often gitignored. So the brief carries the constitution's Tooling and Tests sections as text, not a path, and says to write or update unit tests for the code it changes.
- `poc-help`: shows `Language` in its status, and for an older PoC whose `CLAUDE.md` lacks the constitution sentence, suggests adding it.
- `poc-verify` and the verifier: unchanged.

### 7. Prerequisites

- Registry additions in `scripts/check-prereqs`, each with a check and install message: `uv`, `node`, `npm`, `go`. For Python, the check is of the project's runner, not the system interpreter. The runner is, in order: the header line's `Runner:` field if set; `poetry run` when the project has `poetry.lock` and no `uv.lock`; `.venv/bin/python` when there is a `.venv` and neither lock file; otherwise **`uv run`, the default** (maintainer decision), which makes `uv` a required prerequisite for a Python PoC. The checker runs `<runner> python -c "import pytest, pytest_cov, coverage"` (for `uv run` and `poetry run`) or `<python> -c ...`. A tool name for this, `python-test` (pytest, pytest-cov, coverage), keeps the registry's one-name-per-check rule. This is new checker code: today `probe()` uses only `command -v` and version calls (**read**).
- Required for the gate, since their failures block (maintainer decision): `ruff` and `mypy` (checked through the project's runner, like `pytest`), `prettier` and `eslint` (through `npm exec --no --`, so they must be in the project's dependencies), `gofmt` (comes with `go`) and `golangci-lint`. A missing one stops the gate with its install message, like any required prerequisite.
- `poc-harden`'s guard line gains `python3` (it now runs `diff_coverage.py`, and the contract test that every file running `` `python3 `` checks it would otherwise fail, `tests/test_prereqs_contract.py`). The coverage step runs a second check for the constitution's tools.

### 8. Pins and readers this change touches

Each changes with the design and is updated in the same commit:

- `skills/poc-start/SKILL.md`: the header template, the wiring text, the steps.
- `evals/cases/poc-start/all-answers.json` and `public-repo.json`: their header regex ends `Repo visibility: private$` / `public$`.
- `tests/test_docs_layout.py`: `WIRING` (and `docs/layout/spec.md`, which it must equal); the rule that `poc-harden` names `<docs>/POC.md`, never `poc-spec/POC.md`, which the gate's text must follow (`<docs>/CONSTITUTION.md`).
- `tests/test_prereqs_contract.py`: the `SKILLS` entry for `poc-harden`, and the registry tool list; `tests/test_check_prereqs.py`: `TOOLS` and the doc test; `docs/prerequisites.md`: new rows.
- `scripts/check-prereqs`: the known-tool list and the new probe.
- `evals/harness/runner.py`: `PLUGIN_DIRS`.
- The mutation harness rows that quote `poc-start` or `poc-harden` text (checked, updated if stale).

## Tests (free, no model)

1. `tests/test_diff_coverage.py`, on real scratch repos: LCOV with relative and absolute `SF:` paths and a subdirectory `--dir`; Go profiles in `set`, `count` and `atomic` modes, a block spanning lines with a blank and a comment line inside, a nested `go.mod`; modified lines, deletion-only hunks, the `+c` form, a rename, uncommitted changes, an untracked file, an untracked `node_modules/`; `--base empty`, a base that is not an ancestor, a base that does not exist; a git config with `diff.mnemonicPrefix`, `diff.noprefix` and `core.quotePath=true`; a config file and a test file left out; a new file missing from the report counted as uncovered; `none`; 79.9 below and 80.0 ok; paths relative; nothing written.
2. Contract tests: constitution sections; constitution tools are registry tools; the header template's new fields; the wiring sentence; the gate text, the override line, the `Next:` line, the immediate `LOG.md` write; `PLUGIN_DIRS` includes `constitutions`; the Node constitution never says bare `npx`.
3. Checker tests for the runner probe (a fake `uv` and `.venv`, a missing `pytest_cov`).
4. Mutation rows: gate step removed, floor 0, a missing file counted as covered, the override not logged, the base ignored, the git-config guards dropped, a lint failure no longer blocking.

## Evals (paid, smoke size until the terms are read)

The runner makes one commit of a fixture today (`evals/harness/runner.py:156`), so it gains a case field `then` naming a second fixture layer applied after the base commit, uncommitted or committed by the field's value. Fixtures: a Python project at base, then new code with tests at about 90% and at about 50%, a new module with no tests, and a Go project at about 90%. Cases in a new `evals/cases/poc-harden/` directory: `coverage-ok` (continues to packaging), `coverage-below` (stops with the result line and `Next:`, nothing packaged, no override line), `coverage-missing-file`, `coverage-old-poc` (no `Base:` field), and `poc-start/records-language` (records `Language`, `Dir` and a 40-character `Base`, writes `<docs>/CONSTITUTION.md`). A grader `file_regex` on `Base: [0-9a-f]{40}` covers the sha, which differs per run. The harden cases grant the test tools and run with `--unsandboxed-ok`.

## Risks

- **80% on a tier 1 PoC of a few hours is strict** and will slow tier 1 down. It is the maintainer's decision.
- **Tests run on the user's machine at harden time**, as `./verify.sh` already does, now under a time limit.
- **Tests written to the number.** The constitution says what must be tested first; the reviewer looks at the change; the gate does not judge quality.
- **The comment heuristic** for files missing from the report can miscount a line or two.
- **The Python runner probe** picks the runner from lock files and `.venv`, defaulting to `uv run`; a project managed another way gets `uv run` and may report a false MISSING. The message says to set `Runner:`.

## Open questions

None. Questions 1 to 4 of draft 2 were answered by the maintainer on 2026-11-27 (see the decisions at the top). Question 5 was settled the same day by the maintainer taking the default: an optional `Runner: <command>` field at the end of the `POC.md` header line overrides the Python runner probe (design 7), unset unless needed; `poc-start` does not write it.

## Deviations during implementation

1. **The gate runs before the review, not after the review stop** (design 5 said after). The first live run of `poc-harden/coverage-below` never reached the gate: `reviewer-lite` reported a MAJOR ("the check has not been run"), harden stopped for the user as designed, and a non-interactive run could go no further. Running the deterministic checks first fails fast, costs nothing, saves a review of code that is about to change, and gives the reviewer code that already passes them; it is still before packaging, which is what the design required. The maintainer had not chosen the position.
2. `diff_coverage.py` takes `--lang`, and `poc-start` copies the constitution with `scripts/copy-constitution` (see `findings.md`).
