# Architecture guide: Python

Checked: 2026-12-04
Evidence: https://github.com/krisfoster/poc-loop/blob/main/docs/architecture/research/python.md

What to build a Python PoC with, by kind of job. Tooling and tests are in the constitution, not here. Datastores are in `datastores.md`, and how the PoC runs (Compose, containers, Kubernetes) is in `running.md`.

How to use it:

- If the customer already runs something for this job and the PoC is meant to prove something about it, use theirs.
- Otherwise take the default. Pick an alternative only when its "when" condition holds, and say which one.
- Pick the simplest shape that answers the PoC's question. Leave out anything the question does not need.
- Versions and licences change. If `Checked:` is more than 6 months old, or a choice depends on a version, a licence or whether a project is maintained, check it with `/spike-loop:poc-research` first.

## Choices

| Job | Default | Alternatives (when) | Avoid |
|---|---|---|---|
| Python version | 3.13 or 3.14 | 3.15 once every heavy native package has wheels for it | 3.10 and older (end of life) |
| HTTP/REST API | FastAPI | Litestar (want msgspec, DTOs and a SQLAlchemy repository layer); Django with Django Ninja (need admin, accounts and an ORM in one box); Flask (small sync service the team knows) | The deprecated `tiangolo/uvicorn-gunicorn-fastapi` image; Flask for async-heavy work |
| Web app with server-rendered pages | Django with templates and htmx 2.x | FastAPI with Jinja2 and htmx (the API is the product, the UI is thin); Streamlit, Gradio or NiceGUI (internal demo UI only) | A separate SPA for forms and tables; htmx 4 until it is marked `latest` |
| gRPC | `grpcio` with `grpc.aio`, generating with `--pyi_out` | connect-python (browsers or gRPC-Web); plain HTTP and JSON when there is no proto contract | `betterproto` 1.x (unmaintained) |
| Background jobs | Dramatiq or RQ on Valkey; Procrastinate when Postgres is the only datastore | Temporal (long multi-step work that must resume after a crash); Celery (existing Celery estate, RabbitMQ); Taskiq (async-first code) | arq (maintenance only); `asyncio.create_task` or `BackgroundTasks` for work that must survive a restart |
| CLI tool | Typer | Click (finer control); argparse (no dependencies allowed) | `typer-slim` (now installs full Typer) |
| Data work and ETL | Polars for transforms, DuckDB for SQL over files and frames | pandas 3 (code or libraries expect pandas); dlt for ingestion; Dagster or Prefect when scheduling or lineage is being evaluated | An orchestrator for a one-shot script; pandas chained assignment (broken in pandas 3) |
| LLM app or agent | The vendor SDK (`anthropic`, `openai`) with pydantic models for structured output | Pydantic AI (switch providers, typed tools); Claude Agent SDK (the agent edits files or runs commands); LangGraph (customer uses LangChain); the `mcp` SDK for MCP servers | A framework before a direct-API version works; real model calls in unit tests |
| Model serving | FastAPI, loading the model once at startup | vLLM (LLM inference, OpenAI-compatible API); BentoML or LitServe (batching, several models) | Loading the model per request |
| Real-time | FastAPI server-sent events (`fastapi.sse`) | WebSockets when the client also sends; Django Channels in a Django app | WebSockets where SSE would do; blocking calls inside `async def` |
| Settings and validation | pydantic 2 and pydantic-settings, one `Settings` class read at startup | Dynaconf (layered config files are a requirement) | Pydantic v1; reading `os.environ` all over the code |
| Database access | SQLAlchemy 2 (`select()`, typed `Mapped[...]`), Alembic, psycopg 3 | SQLModel (simple CRUD); asyncpg (raw async speed); the Django ORM in Django | psycopg2; SQLAlchemy 1.x `Query` style |
| Logging and tracing | structlog JSON logs with a request ID | OpenTelemetry when the PoC spans services or observability is being evaluated | `print` left in; OpenTelemetry logs as a hard dependency (still in development) |
| Container image | Multi-stage uv build, `python:3.x-slim` or a Docker Hardened Image runtime, non-root, exec-form `CMD` | Distroless runtime | Alpine with native wheels; copying the host `.venv`; shell-form `CMD` |

## Structure

- One package under `src/<name>/`: `api/` or `cli/` (routes or commands only), `services/` (the logic the success check tests), `domain/` (plain types and rules, no I/O), `adapters/` (database, external APIs, LLM clients behind small `Protocol`s so tests use fakes). Keep it flat until a layer has more than a few files.
- Wire dependencies in one place (FastAPI `Depends` or constructor arguments), not module globals.
- Raise a few domain exceptions (`NotFound`, `Conflict`, `UpstreamFailed`) from services and translate them once at the edge (exception handlers, CLI exit codes).
- Use `async def` when the service mostly waits on the network (LLM APIs, other services). Otherwise sync is simpler.
- SQLite for a single-user PoC and for tests; Postgres in a container once there is concurrency or the customer runs Postgres.
