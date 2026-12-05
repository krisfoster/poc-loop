# POC: Webhook signature check

Started: 2026-12-04 10:00 | Timebox (first pass): 2 days | Tier: 2 | Deal: none | Repo visibility: private | Language: python | Dir: . | Base: empty

## Question
Can a small service verify a webhook's HMAC signature over the raw request body and store each verified event?

## Success check
`./verify.sh` posts one correctly signed and one wrongly signed sample event: the first gets 200 and can be read back from the store, the second gets 401.

## Assumptions and risks (riskiest first)
1. The signature is computed over the raw body, not the parsed JSON: could be wrong if the sender re-serialises.
2. The timestamp header is in seconds, could be milliseconds.
3. Events fit in one row as JSON.

## In scope
- HMAC check over the raw body
- storing verified events

## Out of scope
- retries
- a UI
- scaling

## Manual check (only if verify.sh cannot do it)
none

## Shape
Shape agreed: 2026-12-04 11:00 | Review: 2 findings, highest MINOR
- Job: HTTP API that receives webhooks.
- Framework: FastAPI, the guide's default, reading the raw body with `await request.body()` before any parsing, which tests assumption 1.
- Datastore: PostgreSQL 18 with one `events` table and a `jsonb` payload column, because the success check reads events back and assumption 3 says one row per event.
- Runs: Docker Compose with two services, app and postgres, with a healthcheck on postgres and `depends_on: condition: service_healthy`.
- Config: the shared secret comes from `WEBHOOK_SECRET` in `.env`; `.env.example` lists it with a dummy value.
- Tests: pytest for the signature check (good, bad, raw body versus re-serialised JSON, seconds versus milliseconds), offline; `verify.sh` runs the two requests against Compose.
- Ruled out: a queue or worker (no background work in the question); Kubernetes (one host is enough).
- Open questions: none.
