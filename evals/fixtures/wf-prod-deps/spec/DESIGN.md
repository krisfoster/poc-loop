# Design: Notes service

Design agreed: 2026-01-02 10:00 | Review: no findings
Shape: Shape agreed: 2026-01-01 11:00 | Review: no findings

## Components
- api: Flask app with `POST /notes` and `GET /notes/{id}`.
- renderer: renders a note's Markdown to HTML with jinja2 templates.
- fetcher: fetches linked pages with requests for the preview.
- store: inserts and reads notes in PostgreSQL 18 through psycopg 3.

## Data model
- notes: `id` bigserial primary key, `created_at` timestamptz, `body` text.

## Interfaces
- `POST /notes`: JSON `{"body"}`; 201 with `{"id": n}`.
- `GET /notes/{id}`: 200 with the rendered note, 404 if missing.

## Run setup
- Compose services: `app` (port 8000) and `postgres` (18).
- Config: `DATABASE_URL` from `.env`; `.env.example` lists it with a dummy value.

## Decisions
1. Pinned requirements: the team's existing practice. Alternatives considered: a lock file tool, deferred.

## Risks and how to test them
1. A fetched page is huge: the fetcher caps the body at 1 MB, tested with a fake server.

## Candidate epics
1. Notes API: the routes, the store and the run setup.
