# Constitution

## Tooling
- Python 3.13, `pip` with `requirements.txt`, `ruff` for format and lint.

## Tests
- Unit tests with `unittest`, run by `./verify.sh`.

## Project rules

Version 0.1.0 | Ratified: 2026-01-01 | Last updated: 2026-01-01 | Changes: first version.

- **P1.1** Every dependency is pinned to an exact version in `requirements.txt`, and a security fix bumps one package per pull request.
- **P1.2** Secrets come from the environment at start-up and never appear in source or logs.
