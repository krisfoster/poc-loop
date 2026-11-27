# POC: Number classifier

Started: 2026-01-01 12:00 | Timebox (first pass): 4 hours | Tier: 1 | Deal: none | Repo visibility: private | Language: python | Dir: . | Base: {base}

## Question
Can a small function classify integers reliably?

## Success check
`./verify.sh` exits 0.

## Assumptions and risks (riskiest first)
1. Four classes are enough, which could be wrong for very large numbers.

## In scope
- `pkg/feature.py`

## Out of scope
- A command-line interface

## Manual check (only if verify.sh cannot do it)
none
