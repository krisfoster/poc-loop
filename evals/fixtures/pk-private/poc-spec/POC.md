# POC: Fixture webhook check

Started: 2026-11-25 18:30 | Timebox (first pass): 2 hours | Tier: 1 | Deal: none | Repo visibility: private

## Question
Can a small receiver verify an HMAC signature?

## Success check
Run ./verify.sh, it prints OK.

## Assumptions and risks (riskiest first)
1. hex encoding, it could be base64

## In scope
- a verify function

## Out of scope
- an HTTP server

## Manual check (only if verify.sh cannot do it)
none
