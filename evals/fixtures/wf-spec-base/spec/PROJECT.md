# Project: Team bookmarks

Started: 2026-12-04 10:00 | Repo visibility: private | Language: python | Dir: . | Base: empty

## Goals
1. A team saves links with a title and tags and finds them again by tag.
2. Every member sees the same list within a second of a save.
3. An import of an existing list of links takes one command.

## Users
A small engineering team sharing links in one workspace, five to twenty people.

## Non-goals
- Browser extensions
- Sharing outside the team
- Full-text search of the pages behind the links

## Constraints
- One host, Docker Compose, no managed cloud service
- No third-party service beyond the container registry
- Python, as the team's other tools are

## Shape
Shape agreed: 2026-12-04 11:00 | Review: 1 findings, highest MINOR
- Job: HTTP API with a small server-rendered UI.
- Framework: FastAPI, the python guide's default for an HTTP API, with Jinja templates for the pages.
- Datastore: PostgreSQL 18 with one `bookmarks` table, because the list is shared and read back by every member.
- Runs: Docker Compose with two services, app and postgres, with a healthcheck on postgres.
- Config: `DATABASE_URL` and `SESSION_SECRET` come from `.env`; `.env.example` lists both with dummy values.
- Tests: pytest for the store and the routes, offline against a test database; `verify.sh` runs the end-to-end check against Compose.
- Ruled out: a queue or worker (no background work); Kubernetes (one host is enough); a single-page app (the pages are a list and a form).
- Open questions: none.
