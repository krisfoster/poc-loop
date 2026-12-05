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

## 2026-12-05 09:30 Paused: design
- Tried: first draft of the design
- Learned: the tunnel question decides how verify.sh gets a real event
- Dead ends: none
- Decision: pause
- Next question: can the provider's staging environment reach a local tunnel?
- Later: none
- State: branch: main; at: 0000000; uncommitted: none; unmerged worktrees: none; waiting on you: the tunnel question; resume: read poc-spec/handoffs/2026-12-05-design.md, then /spike-loop:poc-design
