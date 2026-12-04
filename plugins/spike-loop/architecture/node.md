# Architecture guide: Node.js and TypeScript

Checked: 2026-12-04
Evidence: https://github.com/krisfoster/poc-loop/blob/main/docs/architecture/research/node.md

What to build a Node or TypeScript PoC with, by kind of job. Tooling and tests are in the constitution, not here. Datastores are in `datastores.md`, and how the PoC runs (Compose, containers, Kubernetes) is in `running.md`.

How to use it:

- If the customer already runs something for this job and the PoC is meant to prove something about it, use theirs.
- Otherwise take the default. Pick an alternative only when its "when" condition holds, and say which one.
- Pick the simplest shape that answers the PoC's question. Leave out anything the question does not need.
- Versions and licences change. If `Checked:` is more than 6 months old, or a choice depends on a version, a licence or whether a project is maintained, check it with `/spike-loop:poc-research` first.

## Choices

| Job | Default | Alternatives (when) | Avoid |
|---|---|---|---|
| Runtime | Node.js 26 LTS | Node 24 (a dependency is not ready for 26); Bun (scripts and CLIs); Deno (its permission model is the point) | Node 20 and older (end of life); odd-numbered and alpha lines |
| Running TypeScript | Node's built-in type stripping, with `erasableSyntaxOnly` and `verbatimModuleSyntax`; TypeScript 6.0 for the type check (see the constitution) | `tsx` (enums, decorators or `paths` aliases are needed) | `ts-node`; TypeScript 7 while typescript-eslint does not support it |
| HTTP/REST API | Hono on `@hono/node-server` | Fastify 5 (long-lived Node service with many plugins); Express 5 (the team or sample code uses Express); NestJS (the customer is a NestJS shop) | Express 4 or Koa for new work; Fastify 6 alpha |
| Full-stack web app | Next.js 16 (App Router), `output: "standalone"` | React Router 8 framework mode (simpler server rendering); SvelteKit (Svelte team); Astro (content sites) | Remix 2 (end of life); Create React App; the Pages Router for new work |
| Frontend only | Vite with React 19 | SvelteKit or Astro in static mode | Webpack-based starters |
| Service-to-service | HTTP and JSON with zod schemas and a generated OpenAPI document | tRPC (TypeScript-only monorepo); Connect-ES or `@grpc/grpc-js` (the contract must be gRPC) | GraphQL unless GraphQL is what is being shown |
| Background jobs | BullMQ on Valkey, in a separate worker entry point (`src/worker.ts`) | pg-boss or graphile-worker (Postgres is present, Valkey is not); Temporal (durable multi-step work) | The old `bull` package; Agenda; timers in the web process |
| CLI tool | commander | `node:util` `parseArgs` (a few flags); oclif (large CLI with plugins) | yargs for new TypeScript CLIs |
| LLM app or agent | The vendor SDK (`@anthropic-ai/sdk`, `openai`), output validated with zod | Vercel AI SDK (chat UI or switching providers); Claude Agent SDK (the agent edits files or runs commands, pin the exact version); Mastra or LangGraph (their graphs or memory are needed) | A framework before the first working prompt; LangChain 0.x samples |
| Real-time | Server-sent events through the framework's helper | `ws` (two-way WebSockets); Socket.IO (rooms and reconnection) | Hand-written long polling |
| Config and validation | `node --env-file-if-exists=.env`, then parse `process.env` once with zod | valibot (browser or edge bundle size matters) | dotenv on Node 24 and later; unvalidated `process.env` reads |
| Database access | Drizzle with committed drizzle-kit migrations | Prisma 7 (team knows it, schema-first, Studio); Kysely (typed SQL, no ORM) | TypeORM, Sequelize; `drizzle-kit push` or `prisma db push` against a shared database |
| Monorepo | One package | pnpm workspaces (two or more deployables or a shared package); Turborepo once builds get slow | Nx or Turborepo for one app |
| Logging and tracing | pino JSON logs to stdout | OpenTelemetry Node SDK when the PoC spans services or observability is being evaluated | `console.log` in services; vendor agents where OpenTelemetry will do |
| Container image | Multi-stage, `npm ci`, run `node` directly as non-root on `node:26-slim` or a Docker Hardened Image | Alpine variants (no native modules) | `npm start` as the main process; dev dependencies in the runtime image; `latest` tags |

## Structure

- `src/main.ts` wires config, logger, database and server. `src/config.ts` holds the zod-parsed environment. `src/http/` holds routes only: parse input, call a service, map errors. One folder per feature holds its service functions, data access, schemas and tests. `src/lib/` holds the logger, errors and shared helpers.
- Keep business logic in plain functions that take their dependencies as arguments, so tests run without HTTP or a database. No DI container unless the framework brings one.
- Throw a few error classes (not found, validation, conflict, upstream) from services and map them to HTTP status in one error handler, with a consistent JSON shape (RFC 9457 problem details).
- Handle `SIGTERM` by closing the server and the database pool.
