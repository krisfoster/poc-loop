# Design: Health beacon

Design agreed: 2026-12-01 11:00 | Review: no findings
Shape: Shape agreed: 2026-12-01 10:00 | Review: no findings

## Components
- api: the HTTP service
- store: SQLite file

## Data model
- checks: `id` integer primary key, `at` text (ISO 8601, UTC), `status` text (`ok` or `failed`)

## Interfaces
- `GET /health`: 200 with `{"status": "ok"}` when the store can be opened, 503 with `{"status": "failed"}` otherwise; every answer is written to `checks`, except a 503 for a store that cannot be opened, which has nowhere to go
- `GET /history?limit={n}`: 200 with the last `n` checks, newest first, `n` at most 100

## Run setup
- One process: `uv run python -m healthsvc`, port 8000
- Data: `HEALTH_DATA_DIR` (default `data/`) holds `checks.db`; the api makes the file on first use
- Test data: none; the tests make a fresh store in a temporary directory

## Decisions
1. The standard library's `http.server` over a framework: two routes and one process. Alternatives considered: FastAPI, more than the project needs.
2. SQLite in one file: one writer, and the history must survive a restart. Alternatives considered: an in-memory list, lost on a restart.
3. Every health answer is stored, failures included: the history is the point of the service. Alternatives considered: store failures only, which hides a long quiet period.

## Risks and how to test them
1. The data directory is missing at start: the api makes it, tested by starting against an empty temporary directory.
2. The history grows without bound: `limit` is capped at 100, tested with 150 stored checks.

## Candidate epics
1. Health answer: `GET /health`, the store and the `checks` table, `verify.sh`.
2. History: `GET /history`, the limit and its cap.
