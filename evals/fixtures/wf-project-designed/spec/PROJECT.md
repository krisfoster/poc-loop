# Project: Webhook relay

Started: 2026-12-05 09:00 | Visibility: private | Language: python | Dir: . | Base: empty

## Goals
1. A sender's signed webhook is verified over the raw body and stored; a bad signature gets 401.
2. An operator can list stored events and replay one to a downstream URL.

## Users
- Platform engineers who run the relay and point senders at it.

## Non-goals
- A web UI.

## Constraints
- Python; PostgreSQL only.

## Shape
Shape agreed: 2026-12-05 09:30 | Review: 1 findings, highest MINOR
- Job: HTTP API that receives webhooks and serves an operator API.
- Framework: FastAPI.
- Datastore: PostgreSQL 18.
- Runs: Docker Compose with `app` and `postgres`.
- Open questions: none.
