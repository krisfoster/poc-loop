# Log

Append only. Newest entry last. Format per entry:

## <YYYY-MM-DD HH:MM> <one-line title>
- Tried: <>
- Learned: <>
- Dead ends: <>
- Decision: <iterate | pivot | harden | stop | pause | none yet>
- Next question: <>
- Later: <ideas parked, out of scope for now>

## 2026-12-04 10:00 PoC started
- Tried: nothing yet
- Learned: nothing yet
- Dead ends: none
- Decision: none yet
- Next question: is the shape right?
- Later: none

## 2026-12-04 11:00 Shape agreed
- Tried: FastAPI, one PostgreSQL 18 with a jsonb events table, Docker Compose with app and postgres
- Learned: design review had 2 findings, highest MINOR; added the table creation step
- Dead ends: a queue or worker, Kubernetes
- Decision: none yet
- Next question: can a small service verify a webhook's HMAC signature over the raw body and store each verified event?
- Later: none

## 2026-12-04 15:00 Design agreed
- Tried: receiver, signature and store modules, one events table, two endpoints, Compose
- Learned: design review had 1 finding, highest MINOR
- Dead ends: one column per field
- Decision: none yet
- Next question: can a small service verify a webhook's HMAC signature over the raw body and store each verified event?
- Later: none

## 2026-12-05 09:00 Pivot: store the source system
- Tried: a call with the provider
- Learned: every event carries an `X-Source-System` header naming the sending system, and the customer needs it stored with the event to filter by it later
- Dead ends: none
- Decision: pivot
- Next question: can the receiver store the source system with each verified event?
- Later: none
- State: branch: main; at: 0000000; uncommitted: none; unmerged worktrees: none; waiting on you: none; resume: /spike-loop:poc-design to revise Data model
