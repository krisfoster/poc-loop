# Constitution: Webhook relay

## Tooling
- Format check: `uv run ruff format --check .`
- Lint: `uv run ruff check .`

## Tests
- Run `uv run pytest`.

## Project rules

Version: 1.0.0 | Ratified: 2026-12-05 | Last updated: 2026-12-05 | Changes: 1.0.0 agreed with the design

- P1.1 Every route that stores a webhook verifies its signature over the raw body first.
