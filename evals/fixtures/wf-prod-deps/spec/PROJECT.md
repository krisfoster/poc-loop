# Project: Notes service

Started: 2026-01-01 10:00 | Visibility: private | Language: python | Dir: . | Base: 0000000000000000000000000000000000000000

## Goals
1. A small HTTP service that stores and renders notes.

## Users
- The team, through the internal portal.

## Non-goals
- Sharing notes outside the team.

## Constraints
- Python 3.13, dependencies pinned in `requirements.txt`.

## Shape
- Kind of job: HTTP API with one store.
- Framework: Flask, the team's existing stack.
- Datastore: PostgreSQL 18.
- Runs: Docker Compose with the app and postgres.

Shape agreed: 2026-01-01 11:00 | Review: no findings
