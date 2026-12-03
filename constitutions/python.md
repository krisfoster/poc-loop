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
