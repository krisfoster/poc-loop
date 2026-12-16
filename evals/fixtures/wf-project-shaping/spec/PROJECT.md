# Project: Webhook relay

Started: 2026-12-05 09:00 | Visibility: private | Language: python | Dir: . | Base: empty

## Goals
1. A sender's signed webhook is verified over the raw body and stored; a bad signature gets 401.
2. An operator can list stored events and replay one to a downstream URL.
3. A replay records its outcome (status code and time) against the event.

## Users
- Platform engineers who run the relay and point senders at it.
- An operator who inspects and replays events after a downstream outage.

## Non-goals
- A web UI.
- Multi-tenant accounts.
- Scaling beyond one host.

## Constraints
- Python; the customer already runs PostgreSQL and wants no new datastore.
- Secrets by name only in the repo, values in `.env`.

## Shape
Shape: proposed, not agreed
- Job: HTTP API that receives webhooks and serves an operator API.
- Framework: FastAPI, the python guide's default for an HTTP API.
- Datastore: PostgreSQL 18 with an `events` table and a `replays` table.
- Runs: Docker Compose with `app` and `postgres`.
- Open questions: whether replays need a retry limit.
