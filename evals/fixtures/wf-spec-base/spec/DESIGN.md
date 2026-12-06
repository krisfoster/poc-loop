# Design: Team bookmarks

Design agreed: 2026-12-04 12:00 | Review: 1 findings, highest MINOR
Shape: Shape agreed: 2026-12-04 11:00 | Review: 1 findings, highest MINOR

## Components
- api: the FastAPI service; every JSON route is under `/api`, and it serves the pages too
- store: PostgreSQL 18 behind one repository module, `app/store.py`, the only code that runs SQL
- web: the server-rendered pages (Jinja templates under `app/templates`), a list and a save form
- cli: a small command-line tool, `bookmarks`, that calls the api for scripted imports

## Data model
- bookmarks: `id` bigserial primary key, `url` text unique, `title` text, `created_at` timestamptz, `created_by` text
- tags: not settled; either a `tags` table with a join table or a text array column on `bookmarks`, decided in the tags epic

## Interfaces
- `POST /api/bookmarks` with `{url, title}`: 201 with the bookmark, 409 when the url exists
- `GET /api/bookmarks`: 200 with the list, newest first; `?tag={name}` filters by tag once tags exist
- `DELETE /api/bookmarks/{id}`: 204, 404 when unknown
- `GET /`: the list page; `GET /new`: the save form

## Run setup
- Compose: `app` on port 8000 and `postgres` with a healthcheck, `app` starting after it is healthy
- Configuration by name only: `DATABASE_URL`, `SESSION_SECRET` in `.env`; `.env.example` lists both
- Test data: `tests/fixtures/bookmarks.json`, ten links

## Decisions
1. One repository module for SQL: the routes stay thin and the store is tested on its own. Alternatives considered: an ORM, more than the project needs.
2. Server-rendered pages over a single-page app: a list and a form need no client state. Alternatives considered: React, ruled out by the Shape.
3. The url is unique: a second save of the same link is a 409, not a duplicate. Alternatives considered: allow duplicates per member, confusing in a shared list.

## Risks and how to test them
1. Two members save the same url at once: `verify.sh` posts the same url twice and expects one 201 and one 409.
2. The list grows past one page: the list route is paged from the start, tested with the ten fixture links and a page size of 4.

## Candidate epics
1. Save and list bookmarks: `POST /api/bookmarks`, `GET /api/bookmarks`, the list page and the save form, the `bookmarks` table, the Compose setup and `verify.sh`.
2. Tags and search: tagging a bookmark on save, listing by tag on the api and the page, and the tag store decision.
