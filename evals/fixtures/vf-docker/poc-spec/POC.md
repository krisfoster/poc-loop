# POC: Fixture container check

Started: 2026-12-03 16:00 | Timebox (first pass): 2 hours | Tier: 1 | Deal: none | Repo visibility: private

## Question
Does the service image start and report its base release?

## Success check
`./verify.sh` exits 0. It starts a container, so it needs Docker.

## Assumptions and risks (riskiest first)
1. The base image is Alpine 3.20.
2.
3.

## In scope
- Starting the container

## Out of scope
- Persistence

## Manual check (only if verify.sh cannot do it)
none
