# Constitution

## Tooling
- Python 3.13, `uv` for environments, `ruff` for format and lint, `mypy --strict` for types.

## Tests
- Unit tests with `unittest`, run by `./verify.sh`. New code is at least 80% covered.

## Project rules

Version 0.2.0 | Ratified: 2026-01-01 | Last updated: 2026-01-02 | Changes: P1.3 added after the design was agreed.

- **P1.1** Secrets (tokens, passwords, keys) come from the environment at start-up and never appear in source, tests, compose files or logs.
- **P1.2** The store is PostgreSQL through psycopg 3; no other datastore is added without an ADR.
- **P1.3** The HTTP layer is FastAPI; every route declares its request and response models.
