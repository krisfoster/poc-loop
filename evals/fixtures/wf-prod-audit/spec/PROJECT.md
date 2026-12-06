# Project: Ledger API

Started: 2026-01-01 10:00 | Visibility: private | Language: python | Dir: . | Base: 0000000000000000000000000000000000000000

## Goals
1. A small HTTP API that records ledger entries and reads them back.
2. Every entry is stored in PostgreSQL so a second service can read it.

## Users
- The finance team, through an internal dashboard.

## Non-goals
- Authentication beyond one admin token; the API sits behind the office network.
- Reporting.

## Constraints
- Python 3.13, FastAPI, PostgreSQL 18 through psycopg 3.
- Configuration from the environment; `.env.example` lists every variable.

## Shape
- Kind of job: HTTP API with one store.
- Framework: FastAPI, the python guide's default for an HTTP API.
- Datastore: PostgreSQL 18, one `entries` table.
- Runs: Docker Compose with the app and postgres.
- Ruled out: SQLite (a second service must read the data), a message broker.

Shape agreed: 2026-01-01 11:00 | Review: 1 findings, highest MINOR
