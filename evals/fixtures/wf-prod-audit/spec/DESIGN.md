# Design: Ledger API

Design agreed: 2026-01-02 10:00 | Review: 1 findings, highest MINOR
Shape: Shape agreed: 2026-01-01 11:00 | Review: 1 findings, highest MINOR

## Components
- api: FastAPI app with `POST /entries` and `GET /entries/{id}`; validates the body with a request model and calls the store.
- store: one module that inserts and reads entries in PostgreSQL 18 through psycopg 3.
- admin: `POST /admin/reset` guarded by the `X-Admin-Token` header, compared in constant time with `LEDGER_ADMIN_TOKEN` from the environment.

## Data model
- entries: `id` bigserial primary key, `recorded_at` timestamptz, `account` text, `amount_cents` bigint, `memo` text.

## Interfaces
- `POST /entries`: JSON `{"account", "amount_cents", "memo"}`; 201 with `{"id": n}`, 422 on a bad body.
- `GET /entries/{id}`: 200 with the entry, 404 if missing.
- `POST /admin/reset`: header `X-Admin-Token`; 204, or 401 when the token does not match.

## Run setup
- Compose services: `app` (port 8000) and `postgres` (18, healthcheck, `depends_on: condition: service_healthy`).
- Config: `DATABASE_URL` and `LEDGER_ADMIN_TOKEN` from `.env`; `.env.example` lists both with dummy values.
- Test data: one sample entry in `tests/data/entry.json`.

## Decisions
1. PostgreSQL, not SQLite: a second service reads the entries. Alternatives considered: SQLite, rejected because one writer and one file do not serve two services.
2. FastAPI: request models give validation and the schema for free. Alternatives considered: Flask, rejected because validation would be hand-written.

## Risks and how to test them
1. The admin token leaks through logs: a test asserts the token never appears in the log output of a failed request.

## Candidate epics
1. Entries API: `POST /entries`, `GET /entries/{id}`, the store and the Compose run setup.
2. Admin: the reset route and its token check.
