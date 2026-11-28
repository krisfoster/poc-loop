# Constitution: Python
Applies to: `pyproject.toml`, `setup.py` or `requirements.txt` in the PoC directory
Prerequisites: uv python-test ruff mypy

## Tooling

`uv` manages the environment and runs every tool. `--locked` keeps `uv.lock` as it is: a command fails rather than change it, though it may install the locked packages into `.venv`. A project that already uses `poetry` or its own `.venv` keeps it, and the commands below run through that instead (`Runner:` in the `POC.md` header line can name another).

| Job | Tool | Command |
|---|---|---|
| Format check | ruff | `uv run --locked ruff format --check .` |
| Lint | ruff | `uv run --locked ruff check .` |
| Type check | mypy | `uv run --locked mypy .` |
| Tests | pytest | `uv run --locked python -m pytest` |

Use `python -m pytest`, not the bare `pytest` command: run as a module, pytest puts the project directory on the import path, so the tests can import the project's own package.

## Tests

- Tests live in `tests/`, in files named `test_*.py`.
- Test the success check's logic first, then each function you add. Cover the error paths you wrote, not only the happy path.
- Keep tests fast and offline: no network calls and no real services. Use fixtures or fakes.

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

Add `coverage.lcov` and `.coverage` to `.gitignore`.
