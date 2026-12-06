<!-- From spike-loop 0.6.0. -->

# Constitution: all PoCs

These rules hold for every PoC, whatever its language. The language constitution that follows adds the tooling and the tests. `/spike-loop:poc-harden` checks them before a PoC is packaged.

## Repository

- No secret is ever committed: no keys, tokens, passwords or connection strings in code, config or docs. Secrets live in `.env`, which is listed in `.gitignore` and never committed.
- `.env.example` lists every variable the code reads, with a dummy value or an empty one.
- A public repo holds no customer names, deal details or internal hostnames. Keep them in `poc-spec/` only if `poc-spec/` is in `.gitignore`.

## Tests and coverage

- Write unit tests as you build, not at the end. Test the logic behind the success check in `poc-spec/POC.md` first.
- At least 80% of the lines you add or change must be covered by the unit tests. `/spike-loop:poc-harden` measures this against the commit the PoC started from (`Base:` in the `POC.md` header line) and blocks below it, as it blocks on failing tests and on format, lint or type errors. You can go on below the floor only by saying so, and the override is written to `poc-spec/LOG.md`.
- Coverage counts lines run, not checks made. A test must assert the behaviour it covers.
- Code with an invariant (parsing and serialising, a round trip, a calculation with a rule that always holds) gets a property test as well as example tests: the test states the rule and a library tries many generated inputs against it. The language constitution names the library. This is guidance: `/spike-loop:poc-harden` does not check it, and the reviewer may flag such code without one as a minor finding.

# Constitution: Python
Applies to: `pyproject.toml`, `setup.py` or `requirements.txt` in the PoC directory
Prerequisites: uv python-test ruff mypy

## Tooling

`uv` manages the environment and runs every tool. `--locked` keeps `uv.lock` as it is: a command fails rather than change it, though it may install the locked packages into `.venv`. A project that already uses `poetry` or its own `.venv` keeps it, and the commands below run through that instead (`Runner:` in the `POC.md` header line can name another).

| Job | Tool | Command |
|---|---|---|
| Format check | ruff | `uv run --locked ruff format --check .` |
| Lint | ruff | `uv run --locked ruff check .` |
| Type check | mypy | `uv run --locked mypy --strict --disallow-any-explicit .` |
| Tests | pytest | `uv run --locked python -m pytest` |

Use `python -m pytest`, not the bare `pytest` command: run as a module, pytest puts the project directory on the import path, so the tests can import the project's own package.

## Types

- Every function and method, tests included, has full type annotations: its parameters and its return type (`-> None` when it returns nothing). The type check runs mypy with `--strict`, which refuses untyped and partly typed code, and `--disallow-any-explicit`.
- Do not use `Any`. Use the precise type, `object` for "anything" you only pass along, a `Protocol` for duck typing, `TypedDict` or a dataclass for structured data, and generics (`TypeVar`) for containers. Where a third-party API truly leaves no choice, keep the `Any` at that boundary, convert to a real type straight away, and mark the line with `# type: ignore[explicit-any]` and a comment saying why, so the exception is visible in review.
- Add type stubs for libraries that ship without them (`uv add --dev types-<library>`), rather than silencing the import.

## Tests

- Tests live in `tests/`, in files named `test_*.py`. Every function and method, tests included, has full type annotations (see Types).
- Test the success check's logic first, then each function you add. Cover the error paths you wrote, not only the happy path.
- Keep tests fast and offline: no network calls and no real services. Use fixtures or fakes.
- For code with an invariant, add a property test with Hypothesis, for example a round trip: `@given(st.text())` over `def test_round_trip(s: str) -> None: assert decode(encode(s)) == s`, with `from hypothesis import given, strategies as st`. Guidance, not a gate.

## Coverage

Report command: `uv run --locked python -m pytest --cov=. --cov-report=lcov:coverage.lcov`
Report file: `coverage.lcov`
Format: lcov
Excluded: `tests/`, `test_*.py`, `*_test.py`, `conftest.py`, `setup.py`, `noxfile.py`, `*.config.*`, `.venv/`
Floor: 80% of new or changed lines

## Setup

When the PoC has no `pyproject.toml` yet, create one, then add the tools as development dependencies:

```sh
uv init --bare        # only when there is no pyproject.toml
uv add --dev pytest pytest-cov ruff mypy
```

When you add a property test, add Hypothesis too: `uv add --dev hypothesis`. Add `.hypothesis/` to `.gitignore`.

Add `coverage.lcov` and `.coverage` to `.gitignore`.

A PoC built on an existing, untyped codebase can exempt the old modules in `pyproject.toml`, so new code is still checked strictly. List only modules that existed before the PoC:

```toml
[[tool.mypy.overrides]]
module = ["legacy_package.*"]
ignore_errors = true
```

## Project rules

Version: 0.1.0 | Ratified: 2026-12-05 | Last updated: 2026-12-05 | Changes: initial

A rule changes only through an ADR in spec/adr/. Rules are one sentence each, numbered `P<article>.<n>` under `### Article <n>: <name>` headings, and are written by `/spike-loop:design` from the agreed design. No rules yet.
