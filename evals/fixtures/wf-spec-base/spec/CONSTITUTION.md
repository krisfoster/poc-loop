# Constitution: all PoCs

These rules hold for every PoC, whatever its language. The language constitution that follows adds the tooling and the tests.

## Repository

- No secret is ever committed: no keys, tokens, passwords or connection strings in code, config or docs. Secrets live in `.env`, which is listed in `.gitignore` and never committed.
- `.env.example` lists every variable the code reads, with a dummy value or an empty one.

## Tests and coverage

- Write unit tests as you build, not at the end.
- At least 80% of the lines you add or change must be covered by the unit tests.

# Constitution: Python

## Tooling

- `uv` manages the environment and the lock file. Run every tool through `uv run`.
- `ruff` formats and lints; `mypy --strict` checks types.

## Tests

- `pytest` with `pytest-cov`. Property tests use `hypothesis`.

## Project rules

Version: 1.0.0 | Ratified: 2026-12-04 | Last updated: 2026-12-04 | Changes: 0.1.0 empty section at project start; 0.2.0 P1.1 and P1.2 from the agreed design; 1.0.0 agreed with the design

A rule in this section changes only through an ADR under `spec/adr/`.

### Article 1: data access

- P1.1 Only the `store` module runs SQL; the `api` and the `cli` call it and never hold a database connection of their own.
- P1.2 Every write to the data goes through the `api`; the `cli` never writes to the store directly.
