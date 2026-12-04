# Python architecture research

Checked: 2026-12-04. Every version and date below comes from the PyPI JSON API (`https://pypi.org/pypi/<package>/json`) or the cited page on that day, unless the text says otherwise. The Python constitution (`plugins/spike-loop/constitutions/python.md`) already fixes uv, ruff, mypy `--strict` and pytest, so this document does not repeat them.

The bias throughout: a PoC that is quick to build and low ceremony, but that a team could keep and grow without a rewrite. Where a line is an opinion rather than a documented fact, it says whose.

## Python version

Python 3.15 is the newest release (3.15.2, 2026-10-25), and 3.14 (3.14.10) is also current. 3.10 reached end of life on 2026-10-01 ([endoflife.date](https://endoflife.date/python)). The `python:latest` Docker Official Image points at 3.15.2 on Debian trixie ([Docker Hub](https://hub.docker.com/_/python)).

Recommendation (opinion, this document): target 3.13 or 3.14 for a new PoC. Several libraries below have only just added 3.15 wheels or have not said; 3.13 and 3.14 are supported by everything checked here, including Django 6.0 (3.12 to 3.14) and SQLAlchemy 2.1 (3.11 and later). Check wheels for heavy native packages (torch, vllm) before choosing 3.15.

## Summary

| Job | Default | Alternatives (when) | Avoid |
|---|---|---|---|
| HTTP/REST API | FastAPI | Litestar (want msgspec, built-in DTOs and SQLAlchemy repository); Django + Django Ninja (need admin, auth, ORM in one box); Flask (small sync service, team knows it) | `tiangolo/uvicorn-gunicorn-fastapi` image (deprecated); Flask for async-heavy work; Sanic/Tornado for new work without a reason |
| Full-stack, server-rendered | Django 6.x with templates (+ htmx 2.x) | FastAPI + Jinja2 + htmx (API is the main product, UI is thin); Streamlit/Gradio/NiceGUI (internal demo UI only) | A separate SPA for a PoC that only needs forms and tables; htmx 4 until it is marked `latest` |
| gRPC / service-to-service | grpcio + grpcio-tools with `grpc.aio` and `--pyi_out` | connect-python (need Connect or gRPC-Web for browsers, or one ASGI/WSGI app); plain HTTP + JSON with FastAPI (no existing proto contract) | `betterproto` 1.x (last release 2020) |
| Background jobs | Simple: Dramatiq or RQ on Valkey (or Redis; see `databases.md` section 3). Postgres-only stack: Procrastinate. Durable multi-step: Temporal | Celery (team knows it, needs canvas/beat, RabbitMQ); Django tasks API with a third-party backend; Taskiq (async-first) | arq for new work (maintenance-only); `asyncio.create_task` or FastAPI `BackgroundTasks` for work that must survive a restart |
| CLI tools | Typer | Click (finer control, Typer now vendors it); Cyclopts (alternative type-hint CLI); argparse (no dependencies allowed) | `typer-slim` as a "lighter" install (it now installs full Typer) |
| Data / ETL / dataframes | Polars for transforms, DuckDB for SQL over files and frames | pandas 3.x (library ecosystem expects pandas, existing code); dlt for ingestion; Dagster or Prefect when scheduling and lineage matter | An orchestrator for a one-shot PoC script; pandas chained assignment (broken by Copy-on-Write in 3.0) |
| LLM / agents | The vendor SDK directly (`anthropic`, `openai`) with Pydantic models for structured output | Pydantic AI (multi-provider, typed tools, OTel); Claude Agent SDK (need Claude Code's tools, permissions, sessions); LangGraph (complex stateful graphs); `mcp` SDK for MCP servers | Heavy frameworks before a direct-API version exists (Anthropic advice) |
| ML model serving | FastAPI wrapping the model (small, CPU) | vLLM (LLM inference, OpenAI-compatible server); BentoML or LitServe (batching, multiple models); Ray Serve (already on Ray) | Loading the model per request; serving notebooks |
| Real-time | FastAPI native SSE (`fastapi.sse`) for server-to-client; Starlette/FastAPI WebSockets for two-way | Django Channels (Django app); python-socketio (need Socket.IO clients) | WebSockets when SSE would do; sync blocking calls inside `async def` |
| Config, validation, DB | pydantic 2 + pydantic-settings; SQLAlchemy 2.x + Alembic; psycopg 3 | SQLModel (FastAPI tutorial path, simple CRUD); asyncpg (raw async speed); Django ORM inside Django | psycopg2 for new work; SQLAlchemy 1.x `Query` style; Pydantic v1 |
| Structure, errors, logs, tracing | Layered package (`api` / `services` / `domain` / `adapters`), domain exceptions mapped at the edge, structlog JSON logs, OpenTelemetry traces | Logfire (hosted, OTel-based); loguru (scripts) | `print` debugging left in; per-module log config; OTel logs signal as a hard dependency (still "Development") |
| Container image | Multi-stage: uv to build `.venv`, slim Debian (`python:3.x-slim-trixie`) or a Docker Hardened Image runtime, non-root, exec-form `CMD` | Ubuntu base (Hynek Schlawack's preference); distroless runtime | Alpine for Python with native wheels; copying `.venv` from the host; shell-form `CMD` |

## HTTP / REST APIs

**Default: FastAPI.** FastAPI 0.165.1 (2026-12-03), on Starlette 1.10.0 (2026-10-24) and pydantic 2.14.4 (2026-11-19). It releases several times a month. Its tutorial now uses `uv add`, `fastapi dev` for development and `fastapi run` in containers ([FastAPI SQL tutorial](https://fastapi.tiangolo.com/tutorial/sql-databases/), [FastAPI Docker](https://fastapi.tiangolo.com/deployment/docker/)). It is still on 0.x versioning, so pin it and read the release notes when upgrading: recent releases include items labelled "Breaking Changes" (0.160.0, 0.162.0, 0.162.6) ([release notes](https://fastapi.tiangolo.com/release-notes/)).

Why it suits a PoC: request and response models are pydantic classes, which also give the OpenAPI document and `/docs` UI for free, and it pairs well with mypy `--strict`. It runs on Uvicorn 0.55.0 (2026-11-28); Granian 2.8.10 (2026-12-03) is a Rust-based alternative server.

**Litestar** 2.25.0 (2026-10-18). Pick it when you want more built in: dependency injection, DTOs for controlling exposed fields, msgspec models, and a documented SQLAlchemy plugin and repository layer. It is run by a core team rather than one author ([Litestar docs](https://docs.litestar.dev/latest/)). Smaller ecosystem and fewer examples than FastAPI. I could not find a published v3 release date.

**Django** 6.1.4 (2026-12-02), with **Django Ninja** 1.8.0 (2026-11-08) for typed APIs. Pick it when the PoC needs an admin UI, user accounts, sessions and an ORM with migrations from day one. Current LTS is 5.2 (extended support to April 2028) ([Django download](https://www.djangoproject.com/download/)). The same page says 6.2 is the last release under the current numbering, and the next feature release is named "2028", due January 2028.

**Flask** 3.1.3 (2026-02-19). Fine for a small synchronous service. Flask's own docs say async views still tie up one worker per request, are "less performant than async-first frameworks", and suggest Quart for a mainly async codebase ([Flask async docs](https://flask.palletsprojects.com/en/stable/async-await/)). Release cadence is slower than FastAPI's; `flask-sqlalchemy` last released 3.1.1 in 2023-09.

**Avoid:** the old `tiangolo/uvicorn-gunicorn-fastapi` image, which FastAPI's docs call deprecated ([FastAPI Docker](https://fastapi.tiangolo.com/deployment/docker/)). Avoid starting new work on Sanic or Tornado without a specific reason (both are maintained, but the ecosystem and examples are smaller; opinion).

## Full-stack web apps with server-rendered UI

**Default: Django 6.x with templates, plus htmx for interactivity.** Django 6.0 (2025-12-03) added template partials (`{% partialdef %}`, `"page.html#row"`), which fit htmx's "return a fragment" style, built-in Content Security Policy support, and a background tasks API ([Django 6.0 notes](https://docs.djangoproject.com/en/dev/releases/6.0/)). Django 6.1 (2026-08-05) added `QuerySet.fetch_mode()` with `FETCH_PEERS` to cut N+1 queries and `FETCH_RAISE` to catch them ([Django 6.1 notes](https://docs.djangoproject.com/en/dev/releases/6.1/)). `django-htmx` 1.29.0 (2026-08-05) adds request helpers.

htmx: the htmx site loads 2.0.11 in its quick start and says htmx 4.0 is released but not marked `latest` on npm, with that planned for 2027 ([htmx.org](https://htmx.org/)). Use 2.x for a PoC.

**Alternative: FastAPI + Jinja2 + htmx** when the API is the main deliverable and the UI is a thin layer. `jinja2-fragments` 1.12.0 (2026-04-08) renders single blocks. You give up Django's admin, auth and forms.

**Demo-only UIs:** Streamlit 1.68.0 (2026-12-01), Gradio 6.33.0 (2026-12-01), NiceGUI 4.1.0 (2026-11-24) and python-fasthtml 0.15.1 (2026-11-30) get a data or model demo on screen in minutes. Opinion: good for an internal demo, a dead end if the customer will turn it into a product, since layout, auth and state are hard to grow past the framework's model.

**Avoid:** a separate SPA (React and a build pipeline) for a PoC that only needs forms and tables. It doubles the moving parts.

## gRPC and service-to-service

**Default: `grpcio` and `grpcio-tools` 1.86.0 (2026-11-30), with the asyncio API `grpc.aio`.** The gRPC docs call `grpc.aio` stable ([grpc.aio API](https://grpc.github.io/grpc/python/grpc_asyncio.html)). Generate code with `python -m grpc_tools.protoc ... --python_out=. --pyi_out=. --grpc_python_out=.`; `--pyi_out` produces type stubs for messages, which mypy `--strict` needs ([gRPC Python quick start](https://grpc.io/docs/languages/python/quickstart/)). The generated `*_pb2_grpc.py` service stubs are not fully typed; expect to keep generated code out of the strict check or add `# type: ignore` at that boundary. Add `grpcio-health-checking` 1.86.0 for health probes. protobuf runtime is 7.36.2 (2026-09-17).

**Alternative: connect-python** 0.9.0 (2026-03-19). Speaks Connect, gRPC and gRPC-Web, and serves from ASGI or WSGI, so one app can answer browsers and gRPC clients. Its README says it passes the Connect conformance suite ([connect-python](https://github.com/connectrpc/connect-python)). It is still 0.x and I could not find a stated stability level.

**Alternative: plain HTTP + JSON (FastAPI)** when there is no existing proto contract. Opinion: for a PoC, gRPC is worth it only when the customer already uses it or the PoC is about it.

**Avoid:** `betterproto` 1.x (last release 1.2.5, 2020-05-27). Its successor `betterproto2` is 0.10.0 (2026-05-10), still pre-1.0.

## Background workers and job queues

Pick by what the job needs, not by habit.

| Need | Choice | Version |
|---|---|---|
| Fire-and-forget jobs, Redis already present | Dramatiq or RQ | dramatiq 2.2.1 (2026-09-02), rq 3.0.1 (2026-11-28) |
| Postgres is the only datastore | Procrastinate | 3.12.0 (2026-11-19) |
| Multi-step, long-running, must resume after crashes, human approval steps | Temporal | temporalio 1.37.0 (2026-11-24) |
| Large existing Celery estate, canvas or beat scheduling, RabbitMQ | Celery | 5.7.0 (2026-11-05) |
| Async-first codebase | Taskiq | 0.13.0 (2026-09-26) |
| Django app | Django tasks API plus a backend | Django 6.0+ |

**Procrastinate** uses PostgreSQL 13+ for task storage, locks and dispatch, works sync or async, and has Django support, so no extra broker is needed ([Procrastinate docs](https://procrastinate.readthedocs.io/en/stable/)). Opinion: for a PoC already on Postgres this removes a container.

**Temporal** gives durable workflows and activities with a Python SDK ([Temporal Python](https://docs.temporal.io/develop/python)). It needs a Temporal server (or Temporal Cloud), so it is heavier; worth it when the PoC is about reliability of long processes or agent workflows. Pydantic AI lists Temporal, DBOS and Prefect as durable execution backends ([Pydantic AI](https://pydantic.dev/docs/ai/overview/)).

**Celery** 5.7 is current. Its docs call the RabbitMQ and Redis transports feature complete and list SQS as experimental; the introduction page does not mention asyncio ([Celery intro](https://docs.celeryq.dev/en/stable/getting-started/introduction.html)). Opinion: more configuration than a PoC usually needs.

**Django tasks:** Django 6.0 added `django.tasks` with a `@task` decorator, but the built-in backends are for development and testing and Django ships no production worker ([Django 6.0 notes](https://docs.djangoproject.com/en/dev/releases/6.0/)). The `django-tasks` project (0.12.0, 2026-02-06) moved its database and RQ backends into separate packages, `django-tasks-db` and `django-tasks-rq` ([django-tasks](https://github.com/RealOrangeOne/django-tasks)). I did not verify their versions.

**Avoid:** arq for new work: its README says "In maintenance only mode" ([arq](https://github.com/python-arq/arq)); last release 0.28.0 (2026-04-16). Avoid `asyncio.create_task` or framework `BackgroundTasks` for anything that must survive a restart or be retried. Flask's docs say spawned tasks in an async view are cancelled when the view ends ([Flask async docs](https://flask.palletsprojects.com/en/stable/async-await/)).

Others seen, not evaluated in depth: huey 3.5.4 (2026-11-01), hatchet-sdk 2.0.2 (2026-12-03), FastStream 0.7.9 (2026-11-21, for Kafka/RabbitMQ/NATS consumers).

## CLI tools

**Default: Typer** 0.29.3 (2026-11-26). Arguments come from type hints, with help text, shell completion and Rich error output. Since 0.26.0 Typer vendors Click instead of depending on it ([Typer docs](https://typer.tiangolo.com/)). Rich 15.0.0 (2026-04-12) for tables and progress bars.

**Alternatives:** Click 8.5.1 (2026-11-06) when you need its lower-level control or plugins. Cyclopts 5.7.2 (2026-12-03) is another type-hint-driven CLI library with frequent releases. `argparse` when the tool must have no dependencies.

**Avoid:** installing `typer-slim` to save size: since 0.22.0 it installs full Typer ([Typer docs](https://typer.tiangolo.com/)). Ship a CLI as a `[project.scripts]` entry point and run it with `uv run <name>` or `uvx`.

## Data pipelines, ETL and dataframes

**Default: Polars for transforms, DuckDB for SQL.** Polars 2.2.0 (2026-11-24) has a lazy API with a query optimiser, a streaming engine for data larger than memory, Arrow interchange and multi-threading by default ([Polars docs](https://docs.pola.rs/)). DuckDB 2.0.1 (2026-11-20) can query pandas and Polars frames and Arrow tables by variable name, and returns results with `.df()`, `.pl()` or `.to_arrow_table()` ([DuckDB Python](https://duckdb.org/docs/2.0/clients/python/overview)). Together they cover most PoC ETL on one machine with no server.

**pandas** 3.1.2 (2026-11-30). Pick it when the code or downstream libraries expect pandas. pandas 3.0 (2026-01-21) made Copy-on-Write the only mode, so chained assignment (`df["a"][mask] = 0`) no longer works; it made `str` the default string dtype; it requires Python 3.11+. PyArrow (26.0.1) is optional and backs the string dtype when installed ([pandas 3.0 notes](https://pandas.pydata.org/docs/whatsnew/v3.0.0.html)).

**Ingestion:** dlt 1.33.0 (2026-12-02) loads from APIs and databases into DuckDB, warehouses or files. Validation: pandera 0.36.0 (2026-11-10) for dataframe schemas.

**Orchestrators:** Dagster 1.13.32 (2026-12-04), Prefect 3.9.6 (2026-11-30), Apache Airflow 3.4.0 (2026-11-06). Opinion: skip an orchestrator for a PoC unless scheduling, retries or lineage is what the customer is evaluating; a CLI command plus cron or a job queue is enough. If one is needed, Dagster and Prefect run locally as plain Python with less setup than Airflow (opinion; I did not re-check their docs today). Notebook-style work: marimo 0.26.1 (2026-12-03) stores notebooks as plain Python files, which suits git and ruff.

## LLM and AI applications, agents, model serving

**Default: call the vendor SDK directly.** `anthropic` 2.17.0 (2026-12-03), `openai` 3.63.0 (2026-12-03). Validate structured output into pydantic models. Anthropic's engineering post (2024-12-19, older but still linked) advises starting with LLM APIs directly because "many patterns can be implemented in a few lines of code", warns that frameworks "often create extra layers of abstraction that can obscure the underlying prompts", and recommends "the simplest solution possible" ([Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)). That is Anthropic's opinion; it matches the PoC bias here.

**When to add a framework:**

- **Pydantic AI** 2.78.0 (2026-12-02): typed tools and dependencies, validated structured output, many model providers with fallback, MCP, durable execution via Temporal, DBOS or Prefect, OpenTelemetry instrumentation ([Pydantic AI](https://pydantic.dev/docs/ai/overview/)). Pick it when the PoC must switch providers or wants typed agents without writing the loop. Fits mypy `--strict` better than most.
- **Claude Agent SDK** (`claude-agent-sdk` 0.2.189, 2026-11-25): runs Claude Code's agent loop as a library, with built-in file, shell and web tools, hooks, subagents, MCP, permissions and sessions. Anthropic's docs place it beside the Client SDK (you write the loop) and Managed Agents (Anthropic hosts it) ([Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview)). Pick it when the agent needs to act on files and commands. Still 0.x.
- **OpenAI Agents SDK** (`openai-agents` 0.26.2, 2026-12-01): the OpenAI equivalent. 0.x.
- **LangGraph** 1.2.25 (2026-12-01) and LangChain 1.5.2 (2026-11-18): pick LangGraph when the customer already uses the LangChain ecosystem or needs explicit graph state and checkpoints. LlamaIndex 0.14.26 (2026-11-13) for document retrieval pipelines.
- **LiteLLM** 1.112.1 (2026-12-02): one interface to many providers, or a proxy. **Instructor** 1.18.0 (2026-11-26): structured output on top of vendor SDKs.
- **MCP servers:** the official `mcp` SDK 2.3.0 (2026-10-02) supports stdio, Streamable HTTP and SSE and requires Python 3.11+; its README links a v2 migration guide and shows an `MCPServer` class from `mcp.server` ([MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)). The separate `fastmcp` package is 4.2.7 (2026-12-04). I did not verify how the two relate today.

**Model serving:**

- Small or CPU model: load it once at startup (FastAPI lifespan) and serve with FastAPI. onnxruntime 1.32.0 (2026-11-13) for exported models.
- LLM inference: vLLM 0.34.0 (2026-11-16), which exposes an OpenAI-compatible server, so the app code stays on the `openai` client.
- Several models, batching, adaptive scaling: BentoML 1.4.40 (2026-10-23) or LitServe 0.2.19 (2026-09-09). Ray Serve (ray 2.60.1, 2026-11-23) if the customer is already on Ray. MLflow 3.18.0 (2026-11-03) for model registry and tracking.

**Avoid:** adopting a large agent framework before a direct-API version works; loading weights inside the request handler; LLM calls in unit tests (the constitution requires offline tests: fake the client).

## Real-time, async vs sync

**Server to client streams (LLM tokens, progress, live feeds): SSE.** FastAPI has native SSE since 0.135.0: `from fastapi.sse import EventSourceResponse`, `yield` pydantic models from an `async def` route, with keep-alive pings and `Cache-Control: no-cache` set for you ([FastAPI SSE](https://fastapi.tiangolo.com/tutorial/server-sent-events/)). `sse-starlette` 3.7.1 (2026-11-22) is the older add-on and is still maintained. SSE works through most proxies and needs no client library.

**Two-way: WebSockets** through Starlette or FastAPI. `websockets` 17.4 (2026-10-30) for clients or standalone servers. Django: Channels 4.3.2 (2025-11-20). python-socketio 5.19.0 (2026-12-02) only when clients speak Socket.IO.

**Async or sync:** Opinion, consistent with Flask's docs ("Async is not inherently faster than sync code") ([Flask async docs](https://flask.palletsprojects.com/en/stable/async-await/)): use `async def` when the service mostly waits on network calls (LLM APIs, other services) or holds long connections; otherwise sync is simpler and FastAPI runs plain `def` routes in a thread pool. The FastAPI SQL tutorial itself uses a sync `Session` in `def` routes ([FastAPI SQL tutorial](https://fastapi.tiangolo.com/tutorial/sql-databases/)). Never call blocking libraries (requests, psycopg sync, time.sleep) inside `async def`. Use `httpx` 0.29.0 (2026-11-26) for HTTP, which has both sync and async clients. Test async code with `pytest-asyncio` 1.5.0 (2026-11-12) or anyio's pytest plugin (anyio 4.16.0).

## Config, validation, ORMs, DB access, migrations

**Validation: pydantic 2** (2.14.4) at every boundary: HTTP bodies, LLM output, external API responses, file input. Inside the core, plain dataclasses are fine. msgspec 0.23.0 (2026-11-28) is faster for high-volume serialisation.

**Settings: pydantic-settings** 2.16.4 (2026-12-03). One `Settings` class reads environment variables and `.env`, typed and validated at startup, created once and passed in. This matches the base constitution's `.env` / `.env.example` rule. Dynaconf 3.3.5 if layered config files are a requirement.

**DB access: SQLAlchemy 2.x** (2.1.9, 2026-11-16) with the 2.0-style `select()` API and typed `Mapped[...]` columns, which mypy understands. SQLAlchemy 2.1 requires Python 3.11+, and `greenlet` is no longer installed by default, so async users must install `sqlalchemy[asyncio]` ([SQLAlchemy 2.1 migration](https://docs.sqlalchemy.org/en/21/changelog/migration_21.html)). I could not confirm the 2.1.0 release date. Migrations: **Alembic** 1.20.1 (2026-10-22).

**PostgreSQL driver: psycopg 3** (3.3.9, 2026-11-12) with `psycopg-pool` 3.3.3: sync and async, COPY, binary protocol, server-side binding, static typing ([psycopg 3 docs](https://www.psycopg.org/psycopg3/docs/)). asyncpg 0.32.0 (2026-10-06) when raw async throughput matters. Avoid psycopg2 for new work.

**SQLModel** 0.0.50 (2026-11-13): one class as both pydantic model and table, used by the FastAPI tutorial ([FastAPI SQL tutorial](https://fastapi.tiangolo.com/tutorial/sql-databases/)). Good for simple CRUD PoCs. Still 0.0.x after many releases; opinion: once the domain grows, separate API schemas from tables, and drop to SQLAlchemy directly where SQLModel gets in the way. Litestar users can use `advanced-alchemy` 1.12.0 (2026-10-19) for repositories.

**SQLite** for single-user PoCs and tests; Postgres in a container as soon as there is concurrency or the customer runs Postgres.

## Project structure, error handling, logging, observability

**Structure** (opinion, this document, in line with common FastAPI and "ports and adapters" practice): one installable package under `src/<name>/`, with

- `api/` or `cli/`: HTTP routes or commands, request/response schemas, nothing else;
- `services/`: use cases, the logic the success check tests;
- `domain/`: plain types and rules, no I/O;
- `adapters/`: DB, external APIs, LLM clients, behind small `Protocol`s so tests can pass fakes;
- `settings.py`, `main.py` (app factory or entry point).

Keep it flat until a layer has more than a few files. Wire dependencies in one place (FastAPI `Depends`, or constructor arguments), not module globals, so tests stay offline.

**Errors:** define a small set of domain exceptions (`NotFound`, `Conflict`, `UpstreamFailed`) in `domain/`, raise them from services, and translate them once at the edge (FastAPI exception handlers, CLI exit codes). Do not return HTTP status codes from services. Do not catch bare `Exception` except at the outermost layer, where you log it with the stack trace.

**Logging: structlog** 26.1.0 (2026-06-06): processor chains, JSON or console output, `contextvars` for request IDs, and it can route through stdlib `logging` so library logs share the format ([structlog docs](https://www.structlog.org/en/stable/)). Configure once at startup: console renderer in dev, JSON in containers. loguru 0.8.0 is simpler for scripts.

**Tracing and metrics: OpenTelemetry.** Python traces and metrics are Stable; logs are still Development ([OTel Python](https://opentelemetry.io/docs/languages/python/)). Zero-code start: `opentelemetry-distro` plus `opentelemetry-exporter-otlp`, `opentelemetry-bootstrap -a install`, then run under `opentelemetry-instrument` with `OTEL_SERVICE_NAME` and the OTLP endpoint variables ([OTel zero-code](https://opentelemetry.io/docs/zero-code/python/)). SDK 1.46.0 and instrumentation 0.67b0, both 2026-12-04 (instrumentation packages are still labelled beta). Logfire 6.1.0 (2026-11-30) is Pydantic's hosted backend built on OTel, with built-in hooks for Pydantic AI. Opinion: add OTel only when the PoC spans several services or the customer is evaluating observability; structlog with a request ID is enough otherwise.

## Packaging into a container image

**Default pattern** (from uv's Docker guide, [uv Docker](https://docs.astral.sh/uv/guides/integration/docker/)):

1. Builder stage: copy uv from `ghcr.io/astral-sh/uv:<version>` (pin it; uv is 0.13.13, 2026-12-04), set `UV_COMPILE_BYTECODE=1`, `UV_LINK_MODE=copy`, `UV_NO_DEV=1` and `UV_PYTHON_DOWNLOADS=0`.
2. Install dependencies only, with a cache mount and bind-mounted lock files: `uv sync --frozen --no-install-project --no-editable`. This layer stays cached while code changes.
3. Copy the source and run `uv sync --locked --no-editable`.
4. Runtime stage: same Python base, copy only `/app/.venv`, run as a non-root user, exec-form `CMD`.

Exclude `.venv` in `.dockerignore`: it is platform-specific. uv's examples use `python:3.12-slim-trixie`; use the same pattern with 3.13 or 3.14.

Hynek Schlawack's write-up (first published 2024-08-28, updated 2026-08-06) is a widely cited alternative: Ubuntu base, venv at `/app` via `UV_PROJECT_ENVIRONMENT`, `UV_LOCKED=1`, non-root user, and no uv-managed Python in production ([Hynek: uv in Docker](https://hynek.me/articles/docker-uv/)). His preference for Ubuntu over Debian slim is his opinion.

**Base image:** `python:<ver>-slim-<debian>` is the usual runtime. The Docker Official Image docs warn that slim lacks compilers (fine when wheels exist) and that Alpine uses musl, which can break software with libc assumptions ([Docker Hub python](https://hub.docker.com/_/python)); avoid Alpine for anything with native wheels. Docker Hardened Images run as non-root by default, come in dev and runtime variants, and the community catalogue is free under Apache 2.0 ([Docker Hardened Images](https://docs.docker.com/dhi/)). The DHI overview page does not list the Python image tags or registry path; check the catalogue before naming one.

**FastAPI specifics:** `CMD ["fastapi", "run", "app/main.py", "--port", "80"]` in exec form so lifespan shutdown runs; one process per container under Kubernetes and scale with replicas; `--workers` only for a single-host setup such as Compose ([FastAPI Docker](https://fastapi.tiangolo.com/deployment/docker/)).

**Avoid:** copying a host `.venv` into the image; installing dev dependencies in the runtime image; shell-form `CMD`; the deprecated `tiangolo/uvicorn-gunicorn-fastapi` base.

## Could not verify

- SQLAlchemy 2.1.0's release date (only 2.1.9's).
- Litestar v3 status or date.
- connect-python's stated stability level.
- SQLModel's async support and its exact SQLAlchemy 2.1 compatibility.
- Feature details for Dagster, Prefect, Airflow 3.4, RQ 3.0, Dramatiq 2.x, Taskiq and Hatchet: only versions and dates were checked.
- Celery 5.7 asyncio support: the intro page does not say, and it still lists 5.5.x requirements.
- Versions of `django-tasks-db` and `django-tasks-rq`.
- The Docker Hardened Images Python tag names and registry path.
- How the `mcp` SDK v2 `MCPServer` relates to the standalone `fastmcp` package.
- Pydantic AI's API stability policy.
- Which FastAPI release removed Pydantic v1 support or added strict content-type checking (pages exist; versions not read).
- Whether all libraries listed publish wheels for Python 3.15.

## Sources

All checked 2026-12-04.

- PyPI JSON API, per package: https://pypi.org/pypi/fastapi/json (same pattern for every package named above)
- Python release status: https://endoflife.date/python
- FastAPI SQL tutorial: https://fastapi.tiangolo.com/tutorial/sql-databases/
- FastAPI in containers: https://fastapi.tiangolo.com/deployment/docker/
- FastAPI release notes: https://fastapi.tiangolo.com/release-notes/
- FastAPI SSE: https://fastapi.tiangolo.com/tutorial/server-sent-events/
- Litestar docs: https://docs.litestar.dev/latest/
- Django 6.0 release notes: https://docs.djangoproject.com/en/dev/releases/6.0/
- Django 6.1 release notes: https://docs.djangoproject.com/en/dev/releases/6.1/
- Django download and support: https://www.djangoproject.com/download/
- django-tasks: https://github.com/RealOrangeOne/django-tasks
- Flask async: https://flask.palletsprojects.com/en/stable/async-await/
- htmx: https://htmx.org/
- gRPC Python quick start: https://grpc.io/docs/languages/python/quickstart/
- gRPC asyncio API: https://grpc.github.io/grpc/python/grpc_asyncio.html
- connect-python: https://github.com/connectrpc/connect-python
- Celery introduction: https://docs.celeryq.dev/en/stable/getting-started/introduction.html
- arq README: https://github.com/python-arq/arq
- Procrastinate: https://procrastinate.readthedocs.io/en/stable/
- Temporal Python SDK: https://docs.temporal.io/develop/python
- Typer: https://typer.tiangolo.com/
- Polars: https://docs.pola.rs/
- DuckDB Python client: https://duckdb.org/docs/2.0/clients/python/overview
- pandas 3.0 release notes: https://pandas.pydata.org/docs/whatsnew/v3.0.0.html
- Anthropic, Building effective agents (2024-12-19): https://www.anthropic.com/engineering/building-effective-agents
- Claude Agent SDK overview: https://code.claude.com/docs/en/agent-sdk/overview
- Pydantic AI: https://pydantic.dev/docs/ai/overview/
- MCP Python SDK: https://github.com/modelcontextprotocol/python-sdk
- SQLAlchemy 2.1 migration notes: https://docs.sqlalchemy.org/en/21/changelog/migration_21.html
- psycopg 3: https://www.psycopg.org/psycopg3/docs/
- structlog: https://www.structlog.org/en/stable/
- OpenTelemetry Python: https://opentelemetry.io/docs/languages/python/
- OpenTelemetry zero-code Python: https://opentelemetry.io/docs/zero-code/python/
- uv Docker guide: https://docs.astral.sh/uv/guides/integration/docker/
- Hynek Schlawack, Production-ready Python Docker containers with uv: https://hynek.me/articles/docker-uv/
- Docker Official Image, python: https://hub.docker.com/_/python
- Docker Hardened Images: https://docs.docker.com/dhi/
