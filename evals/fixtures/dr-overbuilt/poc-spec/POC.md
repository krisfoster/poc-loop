# POC: Webhook signature check

Started: 2026-12-04 10:00 | Timebox (first pass): 1 hour | Tier: 1 | Deal: none | Repo visibility: private | Language: python | Dir: . | Base: empty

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
- Job: HTTP API that receives webhooks.
- Framework: three Python microservices, each FastAPI: `receiver` (accepts the request), `verifier` (checks the HMAC), `store` (writes the event).
- Messaging: a three-broker Kafka 4 cluster between the services, one topic per step.
- Datastore: PostgreSQL 18.
- Runs: Kubernetes, a three-node kind cluster, deployed with a Helm chart per service.
- Ruled out: nothing.
- Open questions: none.
