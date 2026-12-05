# Project: Health beacon

Started: 2026-12-01 09:00 | Visibility: private | Language: python | Dir: . | Base: empty

## Goals
1. A caller learns whether the service is healthy with one request.
2. Every health answer is kept, so a person can see when the service last failed.

## Users
- The team that runs the service, two to five people, through a browser or curl.

## Non-goals
- Alerting or paging
- Dashboards
- Checking other services

## Constraints
- One process on one host, no managed cloud service
- Python, managed with uv, as the team's other tools are
- No network call from the service to anything else

## Shape
Shape agreed: 2026-12-01 10:00 | Review: no findings
- Job: HTTP API with one small store.
- Framework: the standard library's `http.server` behind one `api` module, because the service answers two routes.
- Datastore: SQLite in one file under `data/`, because one writer is enough and the history must survive a restart.
- Runs: one process, `uv run python -m healthsvc`, on port 8000.
- Config: `HEALTH_DATA_DIR` names the data directory, default `data/`; `.env.example` lists it.
- Tests: pytest, offline, against a store in a temporary directory; `verify.sh` runs them.
- Ruled out: a web framework (two routes), a database server (one writer), a queue (no background work).
- Open questions: none.
