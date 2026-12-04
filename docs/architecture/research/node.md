# Node.js and TypeScript: framework and architecture research

Research date: 2026-12-04. Every version and release date below was read from the npm registry (`https://registry.npmjs.org/<package>`, `dist-tags.latest` and its `time` entry) or the Node.js release data on that day, unless a row says otherwise. Every URL in the Sources list was checked on 2026-12-04.

Scope: which framework and architecture a Spike Loop PoC should pick for a given kind of job. Tooling and tests (prettier, eslint, tsc, vitest, fast-check, 80% coverage floor) are already fixed by `plugins/spike-loop/constitutions/node.md` and `base.md` and are not repeated here, except where this research found a problem with them (see "Finding for the constitution" below).

The bias throughout: fast to build, low ceremony, but not a dead end if the PoC grows. Statements marked **Opinion** are the judgement of this document's author (the research agent), not a cited source.

## Summary

| Job | Default | Alternatives (and when) | Avoid |
|---|---|---|---|
| Runtime | Node.js 26 LTS (Active LTS since 2026-10-28) | Node 24 (Maintenance LTS) if a dependency is not ready for 26; Bun 1.4 for scripts and CLIs; Deno 2.9 when its permission model or tooling is the point | Node 20 (EOL 2026-04-30), odd-numbered lines, Node 27 alpha |
| Running TypeScript | Node's built-in type stripping (stable) with `erasableSyntaxOnly`; `tsc --noEmit` for checks | `tsx` when you need enums, decorators or `paths` without a build | `ts-node`; relying on `--experimental-transform-types` (removed in Node 26) |
| HTTP/REST API | Hono 4 on `@hono/node-server` | Fastify 5 for a long-lived Node-only service with heavy plugin needs; Express 5 when the team or sample code already uses it; NestJS 12 when the customer is a NestJS shop | Express 4 for new work, Koa for new work, Fastify 6 alpha |
| Full-stack web app | Next.js 16 (App Router) | React Router 8 (framework mode) for a simpler React SSR model; SvelteKit 3 for a Svelte team; Astro 7 for content-heavy sites | Remix 2 (EOL), Create React App, Pages Router for new work |
| SPA / frontend only | Vite 8 + React 19 | SvelteKit or Astro in static mode | Webpack-based starters for new work |
| Service-to-service | Plain HTTP + JSON with a shared zod schema and OpenAPI | tRPC 11 inside a TypeScript-only monorepo; Connect-ES 2 or `@grpc/grpc-js` when the contract must be gRPC/protobuf | GraphQL for a PoC unless GraphQL is what is being shown |
| Background jobs | BullMQ 6 (on Valkey or Redis; see `databases.md` section 3) | pg-boss 12 or graphile-worker when Postgres is already there and Redis is not; Temporal for multi-step durable workflows | Bull (v3, superseded by BullMQ), Agenda for new work, `setInterval` in the web process |
| CLI tool | commander 15 | `node:util` `parseArgs` for a tiny script; citty for a small ESM CLI; oclif 5 for a large plugin-based CLI | yargs for new TS-first CLIs (works, but heavier typing) |
| LLM / AI app | The provider's own SDK (`@anthropic-ai/sdk`, `openai`) plus a few functions | Vercel AI SDK 7 for multi-provider or streaming chat UI; Claude Agent SDK for a Claude Code style agent loop; Mastra or LangGraph when you need their graph or memory features | Adding a framework before the first working prompt; LangChain v0.x code samples |
| Real-time | SSE via the HTTP framework's helper for server-to-client streams | `ws` 8 for two-way WebSockets; Socket.IO 4 when you need rooms, reconnection and fallbacks | Long polling written by hand |
| Config and validation | zod 4, parsing `process.env` at startup; Node `--env-file` | valibot 1 when bundle size matters (browser, edge) | dotenv for new Node 24+ projects (built in now); unvalidated `process.env` reads |
| DB access | Drizzle ORM 0.45 with drizzle-kit migrations | Prisma 7 for schema-first with Studio and generated client; Kysely for a typed query builder only | TypeORM and Sequelize for new work; `drizzle-kit push` against shared databases |
| Structure and monorepo | Single package, feature folders, thin HTTP layer | pnpm workspaces when there are two or more deployables; add Turborepo 2 only when builds get slow | Nx or Turborepo for a single-app PoC |
| Logging and observability | pino 10 (JSON to stdout); OpenTelemetry Node SDK when tracing is in scope | Framework-native logger (Fastify uses pino already) | `console.log` in services; vendor-specific agents when OTel will do |
| Container image | Multi-stage build, `npm ci`, run `node` directly as non-root on `node:26-slim` or a Docker Hardened Image | `-alpine` variants when size matters and no native modules; DHI `-dev` for the build stage | `npm start` as PID 1, single-stage images with dev deps, `latest` tags |

## Finding for the constitution

The setup line in `plugins/spike-loop/constitutions/node.md`, `npm install --save-dev typescript typescript-eslint`, now fails or forces a conflict. On 2026-12-04 `typescript@latest` is 7.0.2 (the Go-based native compiler, stable since 2026-07-08), while `typescript-eslint@8.74.0` (2026-11-23) declares the peer range `typescript >=4.8.4 <6.1.0`. TypeScript 7.0 ships without the JavaScript compiler API that typescript-eslint loads, and the TypeScript team expects 7.1 to bring it back. Until typescript-eslint supports 7.x, pin `typescript@~6.0` (6.0.3, 2026-04-16) for any PoC that uses typescript-eslint. The TypeScript 7.0 announcement says the stable package is published as `typescript` with the `tsc` entry point, so `tsc --noEmit` itself works on 7.0. Sources: npm registry; [TypeScript 7.0 announcement](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/); [typescript-eslint issue #12518](https://github.com/typescript-eslint/typescript-eslint/issues/12518). The workaround of installing both compilers side by side comes from a third-party post and was not tested here.

## Runtime

**Default: Node.js 26 LTS.** The Node.js release schedule lists v26 "Lithium" as starting 2026-05-05, LTS from 2026-10-28, maintenance from 2027-10-20 and end of life 2029-04-30. The newest release on 2026-12-04 is v26.14.0 (2026-11-30). Node 24 "Krypton" entered maintenance on 2026-10-20 and is supported until 2028-04-30 (latest v24.23.0, 2026-11-30). Node 22 ends 2027-04-30 and Node 20 ended on 2026-04-30. Source: [nodejs/Release schedule.json](https://github.com/nodejs/Release/blob/main/schedule.json), [Node dist index](https://nodejs.org/dist/index.json).

The schedule itself has changed. From Node 27 there is one major per year (April), every major becomes LTS in October, and there is a six-month alpha channel from October (27.0.0-alpha builds exist now). Node 26 is the last release under the old two-a-year model. Source: [Evolving the Node.js Release Schedule](https://nodejs.org/en/blog/announcements/evolving-the-nodejs-release-schedule). For a PoC, pick the current Active LTS, and never an alpha.

**Native TypeScript.** In the Node v26.14.0 docs, type stripping is "Stability: 2 - Stable" (made stable in v25.2.0 and v24.12.0). It only erases types: enums, namespaces with runtime code, parameter properties and import aliases need transformation and fail, decorators are a parse error, `tsconfig.json` is ignored (so `paths` aliases do not work; use `#` subpath imports instead), and `--experimental-transform-types` was removed in v26.0.0. Source: [Node.js TypeScript docs](https://nodejs.org/api/typescript.html). Practical advice: set `"erasableSyntaxOnly": true` and `"verbatimModuleSyntax": true` in `tsconfig.json` so the type checker rejects syntax Node cannot strip, write `import type` for types, and run `node src/main.ts` directly in development and in the container. Keep `tsc --noEmit` as the type check, as the constitution already says. NestJS is the main case where this does not work, because it depends on decorators; there use the Nest CLI build or `tsx`.

Other built-ins that remove dependencies: `--env-file` and `--env-file-if-exists` are no longer experimental as of v24.10.0 and v22.21.0 ([CLI docs](https://nodejs.org/api/cli.html)); the global `WebSocket` client is stable since v22.4.0, but there is no built-in WebSocket server, and the global `EventSource` is still experimental behind a flag ([globals docs](https://nodejs.org/api/globals.html)).

**Bun 1.4.5 (2026-11-19).** Bun 1.4 is the first release written in Rust (1.3.14 was the last Zig release) and its post claims a large jump in Node test-suite compatibility. Source: [Bun 1.4 blog](https://bun.com/blog/bun-v1.4). It suits scripts, CLIs (`bun build --compile`) and fast local tooling. Opinion: do not make it the default server runtime for a PoC that a customer may run on their own platform, because some libraries name Node only. For example, the Temporal TypeScript SDK supports Node 20, 22 and 24 only ([sdk-typescript README](https://github.com/temporalio/sdk-typescript)).

**Deno 2.9.** Released 2026-06-25, adds `deno desktop` (experimental) and reads npm, pnpm, Yarn and Bun lockfiles. Source: [Deno 2.9 blog](https://deno.com/blog/v2.9). The npm `deno` package is at 2.9.6 (2026-08-27); a third-party release tracker lists 2.9.7 on 2026-09-17, so check GitHub releases for the exact latest. Pick it when its permission sandbox or all-in-one tooling is what the PoC is showing.

## HTTP / REST APIs

| Framework | Latest (date) | Notes |
|---|---|---|
| Hono | 4.13.23 (2026-11-26); `@hono/node-server` 2.1.11 (2026-11-20) | Web-standard `Request`/`Response`, runs on Node, Bun, Deno, Workers. `@hono/zod-openapi` 1.6.4 (2026-12-04) gives typed routes plus an OpenAPI document. |
| Fastify | 5.12.8 (2026-11-02) | Mature, fast, schema-first, plugin system, uses pino. v6 is in alpha (alpha.1 to alpha.4, Aug to Sep 2026 per a release tracker). LTS policy: a major gets security fixes for six months after the next major ships ([Fastify LTS](https://fastify.dev/docs/latest/Reference/LTS/)). |
| Express | 5.3.0 (2026-10-09) | 5.x is the npm default since 5.1 (March 2025) and has a published LTS strategy ([Express blog](https://expressjs.com/2025/03/31/v5-1-latest-release)). 5.3.0 fixed `Content-Length`/`Transfer-Encoding` handling and upgraded dependencies for CVEs ([releases](https://github.com/expressjs/express/releases)). Async handler errors are forwarded in v5. |
| NestJS | `@nestjs/core` 12.6.3 (2026-11-26) | v12 (mid 2026) moved the core packages to ESM, added Standard Schema validation in `@Body`/`@Query`, and defaults new ESM projects to Vitest (secondary coverage: [InfoQ](https://infoq.com/news/2026/04/nestjs-12-roadmap-esm); official [migration guide](https://docs.nestjs.com/migration-guide)). |
| Koa | 3.3.0 (2026-11-03) | Maintained, but small ecosystem compared with the above. |

**Default: Hono.** Opinion: it has the least ceremony, typed routing and validation with zod, and code that ports between Node, Bun, Deno and edge platforms, which keeps options open if the PoC grows into a serverless or edge deployment. Its web-standard handlers are also easy to test with Vitest without a running server (`app.request(...)`).

**Pick Fastify** for a long-running Node service where you want its plugin ecosystem (auth, rate limiting, swagger), built-in JSON schema validation and pino logging. Stay on v5 until v6 is stable.

**Pick Express 5** when the customer's code, sample or team already uses Express; the middleware ecosystem is the largest. Do not start new work on Express 4.

**Pick NestJS** only when the customer is a NestJS shop or the PoC is meant to show an enterprise layered structure (modules, DI, guards). It costs more ceremony and its decorators rule out Node's native type stripping.

## Full-stack web apps and frontends

| Framework | Latest (date) | Notes |
|---|---|---|
| Next.js | 16.5.0 (2026-12-02) | React 19 (react 19.3.1, 2026-10-14). App Router, Server Components, Turbopack. The 16.4 blog post covers lazy compilation and Cache Components ([Next.js blog](https://nextjs.org/blog)). No 16.5 post was found on 2026-12-04. |
| React Router | 8.5.3 (2026-11-24) | v8 released 2026-06-17, first under a yearly major cadence. The v8 post marks React Router v6 and Remix v2 end of life; v7 still gets security fixes ([React Router v8](https://remix.run/blog/react-router-v8)). |
| Remix 3 | not verified | Remix 3 drops React. A release candidate was published on 2026-08-31 with a target of 2026-10-02 ([Remix 3 RC](https://remix.run/blog/remix-3-release-candidate)). Whether the stable release shipped could not be confirmed. |
| SvelteKit | 3.5.0 (2026-12-04) | v3 stable around 2026-10-01, config moved into the Vite config, requires Vite 8 and Svelte 5 ([SvelteKit 3 RC post](https://svelte.dev/blog/sveltekit-3-release-candidate), [Netlify changelog](https://www.netlify.com/changelog/2026-10-01-sveltekit-3/)). |
| Astro | 7.4.14 (2026-12-01) | v7 (June/July 2026; sources disagree on the day) moved to a Rust compiler and Vite 8; Astro DB is deprecated ([Astro 7](https://astro.build/blog/astro-7/)). |
| Vite | 8.4.1 (2026-12-02) | v8 stable 2026-03-12, Rolldown as the single bundler ([Vite 8](https://vite.dev/blog/announcing-vite8)). |

**Default: Next.js 16 (App Router)** for a PoC that needs pages, server-side data and an API in one deployable. Opinion: it has the largest body of examples and integrations (auth, AI SDK UI, ORMs), which shortens a PoC, and it is a common customer stack. Use Route Handlers for small APIs; move to a separate Hono or Fastify service once the API has its own consumers. Build with `output: "standalone"` for a small container image.

**Pick React Router 8 (framework mode)** when you want server rendering with a simpler loader/action model and less framework magic than Server Components. **Pick SvelteKit 3** for a Svelte team. **Pick Astro 7** for content or documentation sites with islands of interactivity.

**SSR versus SPA.** Opinion: an internal tool or dashboard behind a login can be a plain SPA (Vite 8 + React 19) talking to a JSON API: one less server model to learn, static hosting, and the API stays reusable. Choose SSR when first-load speed, SEO or server-only secrets in page code matter. Avoid Create React App and the Next.js Pages Router for new work, and avoid Remix 2 (end of life).

## Service-to-service: REST, tRPC, gRPC

- **Default: HTTP + JSON with an OpenAPI contract** generated from zod schemas (`@hono/zod-openapi`, or `@fastify/type-provider-zod` 1.0.4, 2026-12-01). Any language can call it, and curl works for demos. Opinion.
- **tRPC** (`@trpc/server` 11.36.3, 2026-12-04): end-to-end types with no code generation, but only between TypeScript client and server. Good inside a pnpm monorepo with a Next.js or React front end and a Node back end. Not a public or cross-language API.
- **gRPC:** use **Connect-ES** (`@connectrpc/connect` 2.3.0, 2026-10-27, from Buf) when you want protobuf contracts and code generation with a friendlier API that also speaks gRPC-Web and plain HTTP/JSON; use **`@grpc/grpc-js`** (1.14.7, 2026-10-29) when you need to match an existing gRPC stack exactly. Choose gRPC only when the customer's estate is already gRPC or streaming RPC is what is being shown.

## Background workers and job queues

| Tool | Latest (date) | Backing store | When |
|---|---|---|---|
| BullMQ | 6.7.12 (2026-12-03) | Redis (v6 also adds a pluggable backend with a PostgreSQL option, per a release mirror; check the [v5 to v6 migration guide](https://docs.bullmq.io/guide/migrations/migrate-from-v5-to-v6)) | Default for queues, retries, delays, rate limits, repeat jobs ("Job Schedulers" replace repeatable jobs in v6). |
| pg-boss | 12.41.0 (2026-12-04) | PostgreSQL | Already have Postgres, do not want Redis. |
| graphile-worker | 0.18.1 (2026-12-02) | PostgreSQL | Same, with low latency via LISTEN/NOTIFY; still 0.x. |
| Temporal TypeScript SDK | `@temporalio/client` 1.27.0 (2026-11-25) | Temporal server | Long-running, multi-step workflows that must survive restarts (sagas, human approval steps). Node only. |

**Default: BullMQ 6** with a separate worker process (same codebase, different entry point, e.g. `src/worker.ts`), so the web process never runs long jobs. Opinion: if the PoC already uses Postgres and job volume is small, pg-boss avoids adding Redis. Reach for Temporal only when durable workflow execution is the thing being shown; it adds a server and a programming model. Avoid the old `bull` package (BullMQ is its successor) and in-process timers for real work.

## CLI tools

- **Default: commander** 15.1.0 (2026-11-07). Small, stable, good help output.
- **`node:util` `parseArgs`**: built in, enough for a script with a few flags.
- **citty** 0.2.2 (2026-04-01): small ESM-first CLI builder from UnJS; still 0.x.
- **oclif** (`@oclif/core` 5.1.15, 2026-12-02): for large multi-command CLIs with plugins and generated docs (the Salesforce and Heroku CLIs use it).
- **yargs** 18.2.0 (2026-09-20): maintained, fine to keep, but commander is simpler for new TS code. Opinion.

Distribution: publish to npm and run with `npx`, or build a single binary. Node's single executable applications are "Stability: 1.1 - Active development" in v26.14.0, and `node --build-sea sea-config.json` (since v25.5.0) builds one in a single step ([SEA docs](https://nodejs.org/api/single-executable-applications.html)). Bun's `bun build --compile` is a simpler alternative when the CLI has no Node-only dependencies.

## LLM and AI applications and agents

**Default: call the provider SDK directly** (`@anthropic-ai/sdk` 1.17.0, 2026-12-03; `openai` 7.69.0, 2026-12-03) and write the loop yourself. Anthropic's "Building effective agents" reports that the most successful teams "weren't using complex frameworks or specialized libraries", recommends starting with the LLM API directly because many patterns are a few lines of code, and warns that frameworks add abstraction that makes prompts harder to debug ([Anthropic](https://www.anthropic.com/engineering/building-effective-agents)). That post is from December 2024 and now carries a note that the tooling landscape has changed; the advice on starting simple still stands, but check tool-specific details against current docs. This is Anthropic's opinion, and also a fair default for a PoC: fewer layers to explain to a customer.

When to add something:

- **Vercel AI SDK** (`ai` 7.1.0, 2026-12-03): one API over many providers, streaming, structured output with zod, tool calling and React hooks for chat UIs. AI SDK 7 (around 2026-06-25) adds WorkflowAgent for durable agent runs and tool approvals ([AI SDK 7](https://vercel.com/blog/ai-sdk-7)). Pick it for a chat UI in Next.js or React, or when the customer wants to swap providers.
- **Claude Agent SDK** (`@anthropic-ai/claude-agent-sdk` 0.3.337, 2026-12-04): the agent loop, tools and context management behind Claude Code. Pick it when the PoC is an autonomous agent that edits files or runs commands. Still 0.x and releases very often: pin the exact version.
- **OpenAI Agents SDK** (`@openai/agents` 0.23.1, 2026-12-01): same idea for OpenAI; 0.x.
- **Mastra** (`@mastra/core` 1.87.0, 2026-12-02) and **LangChain / LangGraph** (`langchain` 1.6.10, `@langchain/langgraph` 1.7.7, both 2026-12-03): pick when you need their workflow graphs, memory, evals or integrations ready made, or the customer has standardised on them. Avoid copying LangChain v0.x examples; the APIs changed at 1.0.
- **MCP**: `@modelcontextprotocol/sdk` 1.32.2 (2026-10-23) to expose or consume tools over the Model Context Protocol.

Architecture advice (Opinion): keep prompts and tool definitions in their own module, validate model output with zod, log every model call with inputs, outputs, token counts and latency (OpenTelemetry spans or pino), and put provider keys in `.env` only. Stream responses to the user with SSE.

## Real-time: WebSockets and SSE

- **Default: Server-Sent Events** for server-to-client streams (LLM tokens, progress, notifications). It is plain HTTP, works through most proxies, and frameworks have helpers (for example Hono's `streamSSE`). Node's own `EventSource` client is still experimental, so browsers are the usual SSE client.
- **`ws`** 8.23.1 (2026-11-27) for two-way WebSockets on Node. Node has a stable global WebSocket client but no server ([globals docs](https://nodejs.org/api/globals.html)). From v26.12.0 `ws` no longer needs the optional `bufferutil` add-on ([ws README](https://github.com/websockets/ws)).
- **Socket.IO** 4.8.4 (2026-09-25) when you need rooms, broadcast, automatic reconnection and a Redis adapter for several instances. It is its own protocol, so clients must use the Socket.IO client.

Opinion: if the PoC will run more than one instance, plan where fan-out happens (Redis pub/sub, or a managed service) before writing the handlers.

## Config, validation and data access

**Validation: zod 4** (4.6.7, 2026-10-12). Zod 4 cut its minimum bundle size substantially and offers Zod Mini ([Zod 4 notes](https://zod.dev/v4)). It implements Standard Schema, as do valibot and ArkType, so libraries that accept Standard Schema (NestJS 12, many form and router libraries) take any of them. **valibot** 1.6.0 (2026-12-04) is smaller after tree shaking ([valibot comparison](https://valibot.dev/guides/comparison)); prefer it for browser or edge bundles. Opinion: zod is the default because AI SDKs, OpenAPI tools and most examples use it.

**Config:** load `.env` with `node --env-file-if-exists=.env` (no dotenv needed), then parse `process.env` once at startup with a zod schema and export a typed `config` object. Fail fast on a missing variable. This also keeps `.env.example` honest, as `base.md` requires.

**Database access:**

| Tool | Latest (date) | Notes |
|---|---|---|
| Drizzle ORM | 0.45.4 (2026-10-08); drizzle-kit 0.31.11 | SQL-like TypeScript schema, no code generation step, light runtime. 1.0 is at release candidate (`rc` tag 1.0.0-rc.6) with breaking changes to relational queries ([v0 to v1 changes](https://orm.drizzle.team/docs/v0-v1-changes)). |
| Prisma ORM | 7.10.1 (2026-10-15) | 7.0 (2025-11-19) made the Rust-free client the default; driver adapters are now required and supplied in your code; MongoDB is not supported in 7 ([Prisma 7](https://www.prisma.io/blog/announcing-prisma-orm-7-0-0)). |
| Kysely | 0.29.9 (2026-11-12) | Typed SQL query builder, not an ORM; still 0.x. |

**Default: Drizzle.** Opinion: for a PoC it is the fastest to start (a schema file and a driver, `better-sqlite3` 13.2.0 or `postgres` 4.2.0 / `pg` 8.23.1), stays close to SQL, and runs anywhere. Be aware that moving from 0.45 to 1.0 will mean a migration. **Pick Prisma 7** when the team knows it, when you want Prisma Studio and a schema-first model with generated client, or when the PoC will be handed to a larger team. **Pick Kysely** when you want typed raw SQL and no ORM. Avoid TypeORM and Sequelize for new work (Opinion: weaker type safety than the above).

**Migrations:** generate SQL migration files and commit them (`drizzle-kit generate` then `drizzle-kit migrate`, or `prisma migrate dev` / `prisma migrate deploy`). Use `drizzle-kit push` or `prisma db push` only against a throwaway local database. Run migrations as a separate step or init container, not on every app start, once more than one instance runs.

## Project structure, monorepos and error handling

**Structure (Opinion):** one package, organised by feature, with a thin transport layer:

```
src/
  main.ts            # composition: config, logger, db, server start
  worker.ts          # optional second entry point for jobs
  config.ts          # zod-parsed env
  http/              # routes and handlers only: parse input, call a service, map errors
  <feature>/         # service functions, data access, schemas, *.test.ts
  lib/               # logger, errors, shared helpers
```

Keep business logic in plain functions that take their dependencies as arguments, so Vitest can test them without HTTP or a database, which helps meet the 80% coverage floor. Avoid a DI container unless the framework brings one (NestJS).

**Monorepo:** add pnpm workspaces only when there are two or more deployables or a shared package (for example web, api, shared schemas). pnpm 12 (12.26.0, 2026-12-02) is a Rust rewrite that keeps pnpm 11's commands, settings and lockfile format, and now reports unknown settings ([pnpm 12](https://pnpm.io/blog/releases/12.0)). Add Turborepo 2 (`turbo` 2.11.13, 2026-11-18) only when task caching starts to pay off; Nx (24.1.1, 2026-12-03) is heavier. Note the constitution runs tools through `npm exec`, so a pnpm workspace PoC needs that checked.

**Error handling (Opinion):** define a small set of error classes (not found, validation, conflict, upstream) in `lib/errors.ts`, throw them from services, and map them to HTTP status codes in one error handler (`app.onError` in Hono, `setErrorHandler` in Fastify, error middleware in Express 5). Return a consistent JSON shape (RFC 9457 problem details is a reasonable choice). Log unexpected errors with the stack once, at the boundary. Handle `SIGTERM` by closing the server and DB pool so container stops are clean.

## Logging and observability

- **pino** 10.4.0 (2026-10-02): structured JSON logs to stdout, fast, used natively by Fastify; `pino-http` 11.0.0 for Express/Node HTTP. Use `pino-pretty` only in development. Redact secrets with pino's `redact` option.
- **OpenTelemetry:** `@opentelemetry/sdk-node` 0.302.0 (2026-12-02) and `@opentelemetry/auto-instrumentations-node` 0.84.1 (2026-12-03); `@opentelemetry/api` 1.10.0. Put the SDK set-up in an `instrumentation.ts` file and load it before the app with `node --import ./instrumentation.ts src/main.ts`; avoid also setting a conflicting `--require ...auto-instrumentations-node/register` in `NODE_OPTIONS` ([OTel Node getting started](https://opentelemetry.io/docs/languages/js/getting-started/nodejs/)). The same page says ESM apps need a loader hook for full auto-instrumentation; check the current ESM notes there before relying on it. Bundling the app can break the hooks.

Opinion: logs are enough for most PoCs. Add OTel traces when the PoC spans several services or the customer's evaluation includes their observability stack; export OTLP so any backend works.

## Packaging into a container image

Practices from the official image maintainers ([docker-node best practices](https://github.com/nodejs/docker-node/blob/main/docs/BestPractices.md)): set `NODE_ENV=production`; run as the built-in non-root `node` user (uid 1000); start with `CMD ["node", "..."]`, not `npm start`, so Node receives `SIGTERM` directly; Node does not behave well as PID 1, so use `docker run --init` or tini/dumb-init; on Alpine, native modules need build tools, so build them in a separate stage.

Recommended shape (Opinion, combining the above with Docker's guidance on multi-stage builds):

1. **deps stage:** copy `package.json` and the lockfile, run `npm ci` (or `pnpm install --frozen-lockfile`) with a BuildKit cache mount for the npm cache.
2. **build stage:** copy source, run the build if there is one (Next.js `output: "standalone"`, Vite build). A plain Node service using native type stripping needs no build step.
3. **runtime stage:** a slim base, `npm ci --omit=dev` (or copy pruned `node_modules`), copy only what runs, `USER node`, `CMD ["node", "src/main.ts"]`.

Base images: the official `node:26-slim` (Debian) is the safe default; `node:26-alpine` is smaller but uses musl, which some native modules dislike. Docker Hardened Images for Node are free under Apache 2.0 from `dhi.io` with a Docker Hub login, and Docker's migration example uses a `-dev` variant for the build stage and the minimal runtime variant for the final stage ([DHI product page](https://www.docker.com/products/hardened-images/), [DHI Node migration example](https://docs.docker.com/dhi/migration/examples/node/)). The examples found use Node 22 and 23 tags; check the [DHI Node catalog](https://hub.docker.com/hardened-images/catalog/dhi/node) for a Node 26 tag before using it. Pin a major version tag (or a digest), never `latest`. Do not copy `.env` into the image; add it to `.dockerignore`.

## Things that could not be verified

- Whether Remix 3 shipped as stable on 2026-10-02 (last confirmed state: release candidate, 2026-08-31).
- A Next.js 16.5 release post (npm shows 16.5.0 on 2026-12-02; the newest post found covers 16.4).
- Exact release day of NestJS 12.0.0 (a PR merge in August 2026 per a mirror; one secondary source gives a wrong year), and of Astro 7.0 (2026-06-22 per Netlify, 2026-07-07 per another source).
- BullMQ 6's PostgreSQL backend: only seen on a release mirror, not on an official BullMQ page.
- Whether AI SDK 7 launched as beta or GA (sources disagree; npm `latest` is now 7.1.0, so it is GA today).
- The latest Deno patch (npm says 2.9.6; a third-party tracker says 2.9.7).
- A Docker Hardened Image tag for Node 26.
- The current recommended OpenTelemetry approach for pure ESM apps (`--import` versus loader hook).
- TypeScript 7.1 date and when typescript-eslint will support TypeScript 7.
- Express 5.3.0's year is inferred from the npm timestamp (2026-10-09); the GitHub releases page omits years.

## Sources

All checked 2026-12-04.

- npm registry, package metadata for every version in this document: https://registry.npmjs.org/
- Node.js release schedule: https://github.com/nodejs/Release/blob/main/schedule.json
- Node.js releases index: https://nodejs.org/dist/index.json
- Evolving the Node.js Release Schedule: https://nodejs.org/en/blog/announcements/evolving-the-nodejs-release-schedule
- Node.js TypeScript docs (v26.14.0): https://nodejs.org/api/typescript.html
- Node.js CLI docs (`--env-file`): https://nodejs.org/api/cli.html
- Node.js globals docs (WebSocket, EventSource): https://nodejs.org/api/globals.html
- Node.js single executable applications: https://nodejs.org/api/single-executable-applications.html
- TypeScript 7.0 announcement (2026-07-08): https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/
- typescript-eslint issue on TypeScript 7: https://github.com/typescript-eslint/typescript-eslint/issues/12518
- Bun 1.4: https://bun.com/blog/bun-v1.4
- Deno 2.9: https://deno.com/blog/v2.9
- Express 5.1 and LTS strategy (2025-03-31): https://expressjs.com/2025/03/31/v5-1-latest-release
- Express releases: https://github.com/expressjs/express/releases
- Fastify LTS policy: https://fastify.dev/docs/latest/Reference/LTS/
- NestJS migration guide: https://docs.nestjs.com/migration-guide
- InfoQ on NestJS 12 (secondary): https://infoq.com/news/2026/04/nestjs-12-roadmap-esm
- Next.js blog: https://nextjs.org/blog
- React Router v8: https://remix.run/blog/react-router-v8
- Remix 3 release candidate (2026-08-31): https://remix.run/blog/remix-3-release-candidate
- SvelteKit 3 release candidate: https://svelte.dev/blog/sveltekit-3-release-candidate
- Netlify changelog, SvelteKit 3 (secondary): https://www.netlify.com/changelog/2026-10-01-sveltekit-3/
- Astro 7: https://astro.build/blog/astro-7/
- Vite 8: https://vite.dev/blog/announcing-vite8
- BullMQ v5 to v6 migration: https://docs.bullmq.io/guide/migrations/migrate-from-v5-to-v6
- Temporal TypeScript SDK README: https://github.com/temporalio/sdk-typescript
- Anthropic, Building effective agents (December 2024, with later note): https://www.anthropic.com/engineering/building-effective-agents
- Vercel AI SDK 7: https://vercel.com/blog/ai-sdk-7
- ws README: https://github.com/websockets/ws
- Zod 4: https://zod.dev/v4
- Valibot comparison (vendor-written): https://valibot.dev/guides/comparison
- Drizzle v0 to v1 changes: https://orm.drizzle.team/docs/v0-v1-changes
- Prisma ORM 7.0.0: https://www.prisma.io/blog/announcing-prisma-orm-7-0-0
- pnpm 12: https://pnpm.io/blog/releases/12.0
- OpenTelemetry Node.js getting started: https://opentelemetry.io/docs/languages/js/getting-started/nodejs/
- docker-node best practices: https://github.com/nodejs/docker-node/blob/main/docs/BestPractices.md
- Docker Hardened Images product page: https://www.docker.com/products/hardened-images/
- DHI Node migration example: https://docs.docker.com/dhi/migration/examples/node/
- DHI Node catalog: https://hub.docker.com/hardened-images/catalog/dhi/node
