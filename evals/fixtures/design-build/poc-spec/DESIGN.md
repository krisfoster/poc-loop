# Design: Webhook signature check

Design agreed: 2026-12-04 15:00 | Review: 1 findings, highest MINOR
Shape: Shape agreed: 2026-12-04 11:00 | Review: 2 findings, highest MINOR

## Components
- receiver: FastAPI app with `POST /webhooks`; reads the raw body, checks the HMAC, stores the event.
- signature: one function, `verify(secret, raw_body, header) -> bool`, constant-time compare.
- store: one module that inserts and reads events with psycopg 3.

## Data model
- events: `id` bigserial primary key, `received_at` timestamptz, `payload` jsonb, `raw_body` bytea.

## Interfaces
- `POST /webhooks`: header `X-Signature` (hex HMAC-SHA256 of the raw body). 200 with `{"id": n}`, 401 on a bad signature.
- `GET /events/{id}`: 200 with the stored payload, 404 if missing.

## Run setup
- Compose services: `app` (port 8000) and `postgres` (18, healthcheck, `depends_on: condition: service_healthy`).
- Config: `WEBHOOK_SECRET` and `DATABASE_URL` from `.env`; `.env.example` lists both with dummy values.
- Test data: one signed sample event in `tests/data/event.json`.

## Decisions
1. Raw body read before any parsing: the signature is over the raw body. Alternatives considered: parsing first, rejected because re-serialised JSON changes the bytes.
2. One table with `jsonb`: events are read back whole. Alternatives considered: one column per field, not needed.

## Risks and how to test them
1. Signature over the raw body: a unit test signs a body with odd spacing; parsing first would fail it.
2. Header is hex, could be base64: a unit test for each; `verify.sh` uses hex.

## Build plan
1. Write docs/components.md listing each component and what it does | done when docs/components.md exists and names receiver, signature and store
2. Signature check with unit tests | done when pytest passes for good, bad, re-serialised and base64 cases
3. Receiver and store against Compose Postgres | done when a signed POST returns 200 and GET returns the event
4. verify.sh end to end | done when ./verify.sh exits 0
