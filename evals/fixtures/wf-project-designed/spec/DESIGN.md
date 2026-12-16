# Design: Webhook relay

Design agreed: 2026-12-05 10:00 | Review: 1 findings, highest MINOR
Shape: Shape agreed: 2026-12-05 09:30 | Review: 1 findings, highest MINOR

## Components
- api: the FastAPI service that receives webhooks and serves the operator routes
- store: PostgreSQL 18 behind one repository module

## Data model
- events: `id` bigserial primary key, `payload` jsonb, `received_at` timestamptz
- replays: `id` bigserial primary key, `event_id` bigint, `status_code` int, `at` timestamptz

## Interfaces
- `POST /hooks`: 202 when the signature verifies, 401 otherwise
- `POST /api/events/{id}/replay`: 200 with the outcome, 404 when unknown

## Decisions
- One repository module runs all SQL.
