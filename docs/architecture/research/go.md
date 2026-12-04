# Go architecture research for PoCs

Checked: 2026-12-04. Every version and date below was read on that day from the project's GitHub releases API or the cited page, unless a line says otherwise.

Scope: which libraries and shapes to pick for common kinds of Go PoC, biased toward something fast to build that can grow without a rewrite. Tooling and tests (gofmt, go vet, golangci-lint, `go test`, rapid, coverage) are already set by `plugins/spike-loop/constitutions/go.md` and are not repeated here.

How to read the recommendations: facts (versions, dates, what a project says about itself) are cited. The choice of "default" in each row is this document's judgement, based on those facts, and is marked as opinion where it goes beyond them. Where a named person holds an opinion, the section says whose it is.

Go itself: the current release is Go 1.27 (1.27.0 released 2026-08-19, latest patch 1.27.4 on 2026-11-10). Go 1.26 is still supported; each major release is supported until two newer ones exist [go-release]. A new PoC should target Go 1.27.

## Summary

| Job | Default | Alternatives (when) | Avoid |
|---|---|---|---|
| HTTP/REST API | `net/http` with Go 1.22+ `ServeMux` patterns | chi (middleware-heavy, still net/http); Huma (want OpenAPI 3.1 docs and validation from Go types); oapi-codegen (spec-first, `std-http-server` + `strict-server`); ogen (spec-first, generated client and server) | Fiber for anything that must use the net/http ecosystem; gorilla/mux for new work |
| Server-rendered web UI | `html/template` + `embed`, add htmx when a page needs partial updates | templ (type-checked components, compiles to Go) | A JS SPA build chain for a PoC that only needs forms and tables |
| gRPC / RPC | Connect (`connectrpc.com/connect`) with buf | grpc-go (required by an existing gRPC stack or advanced gRPC features) | Hand-run `protoc` scripts in place of `buf generate` |
| Background jobs | River on Postgres (transactional enqueue) | Temporal (long-running, multi-step workflows); Asynq (Redis already present) | Hand-built goroutine queues for work that must survive a restart |
| CLI tool | cobra (subcommands) or the standard `flag` package (one command) | kong (struct-tag CLIs); urfave/cli v3 | viper unless you need its file-watching and many sources |
| Config | Environment variables read into a struct (`os.Getenv` or caarlos0/env) | koanf (layered files, env, flags) | viper for small apps (dependency weight, forced lowercase keys) |
| Kubernetes operator | Kubebuilder scaffold on controller-runtime | Operator SDK (OLM packaging); plain client-go informers for a tiny controller | Mixing controller-runtime and client-go minor versions it was not tested with |
| LLM / AI app | Official provider SDK (anthropic-sdk-go, openai-go, go-genai) plus official MCP Go SDK | Genkit for Go (flows, tracing, many providers); Eino; LangChainGo | Frameworks for a single-provider PoC that needs only one call loop |
| Concurrency and shutdown | `context` everywhere, `signal.NotifyContext`, `http.Server.Shutdown`, `errgroup` | `sync.WaitGroup.Go` (Go 1.25+) when errors are not returned | Goroutines with no owner or cancel path |
| Database access | pgx v5 + sqlc (Postgres); `database/sql` + sqlc for SQLite/MySQL | ent (graph-like schemas, codegen); GORM (CRUD-heavy, team knows it); bun | sqlx for new work (last release 2024-04) |
| Migrations | goose (SQL files, `embed`, library use) | golang-migrate; Atlas (declarative schema, note licence split) | Auto-migrate from ORM models as the only migration path |
| Layout, DI, errors | `cmd/<app>/main.go` + `internal/`, manual wiring in `main`, wrapped errors with `%w` | uber-go/fx when many long-lived components need lifecycle hooks | golang-standards/project-layout as a template; google/wire (archived) |
| Logging and observability | `log/slog` (JSON handler), OpenTelemetry Go SDK | otelslog bridge to send slog records to OTel | Third-party logger as the API surface in new code |
| Container image | Multi-stage Dockerfile, `CGO_ENABLED=0`, distroless `static-debian13:nonroot` (or scratch) | ko (no Dockerfile, SBOM by default); a hardened minimal base image | Shipping the `golang` build image; unpinned distroless names |

## 1. HTTP and REST APIs

**Default: the standard library.** Since Go 1.22, `http.ServeMux` matches methods and path wildcards (`GET /posts/{id}`), exposes them through `Request.PathValue`, returns 405 with an `Allow` header for a wrong method, and resolves overlaps by "most specific wins", panicking at registration on a real conflict [go-routing]. That covers most PoC routing. The same post says third-party frameworks remain a fine choice for programs with advanced routing needs (Jonathan Amsterdam, Go team, 2024-02-13; source is old but still the reference). Go 1.25 added `http.CrossOriginProtection`, a token-free CSRF guard based on Fetch metadata [go1.25]. Go 1.27 adds `httptest.NewTestServer` (in-memory network for `testing/synctest`) and switches `encoding/json` to the v2 implementation with v1 behaviour kept [go1.27].

Opinion (this document): start with `net/http` and plain `func(http.Handler) http.Handler` middleware. Any net/http-compatible router or generator below can be added later without rewriting handlers.

**Credible alternatives**

- chi v5.5.0 (2026-10-14) [gh-releases]. Stays on `http.Handler`, adds route groups, sub-routers and a middleware set. Pick it when you want grouped middleware without writing it.
- Huma v2.41.0 (2026-11-17) [gh-releases]. Describes APIs with OpenAPI 3.1 and JSON Schema from Go types, with "bring your own router"; its README shows `humago` for the Go 1.22+ standard router and `humachi` for chi [huma-site] [huma-gh]. Pick it when the PoC must show an OpenAPI document or Swagger-style docs and you want code-first.
- oapi-codegen v2.9.0 (2026-11-21) [gh-releases]. Spec-first: generates server stubs for `net/http` (`std-http-server`), chi, Echo (v4 and v5), Fiber (v2 and v3), Gin, gorilla/mux and Iris, and a typed `StrictServerInterface`. Supports OpenAPI 3.0 and 3.1, not 2.0. Generated servers need Go 1.26+. The import path moved to `github.com/oapi-codegen/oapi-codegen/v2` from v2.3.0 [oapi-codegen]. Pick it when the customer hands you a spec.
- ogen v1.27.0 (2026-12-02) [gh-releases]. Spec-first generator of both client and server. Not researched in depth here.
- Echo v5.4.7 (2026-11-20). v5.0.0 (2026-01-18) made `Context` a struct, uses `log/slog`, and changed the import path; v4 gets security and bug fixes until 2026-12-31 [echo-v5]. If you choose Echo, start on v5, since v4 support ends this month.
- Gin v1.12.0 (2026-02-28) [gh-releases]. Widely used; fine if the team already knows it. Fewer releases this year than chi or Echo.

**Avoid**

- Fiber v3.7.0 (2026-11-09) is built on fasthttp, not `net/http`. Its README says adapted net/http handlers "don't get access to `fiber.Ctx` features and incur the overhead of the compatibility layer", and that its use of `unsafe` means it "may not always be compatible with the latest Go version" [fiber]. Opinion: that is a poor trade for a PoC that may need OpenTelemetry, Connect or other net/http middleware.
- gorilla/mux for new work: last release v1.8.1 (2023-11-05), last push 2024-08-15 [gh-releases]. The standard mux now covers its main features.

## 2. Web apps with server-rendered UI

**Default:** `html/template` (contextual auto-escaping) with templates and static files compiled in through `embed`, served by the same `net/http` server. Add htmx when a page needs partial updates without a JS build step.

- htmx: v4.0.0 shipped 2026-08-28 with renamed attributes and events (for example `hx-optimistic` to `hx-pending`) and SSE moved to an extension; the latest is v4.0.2 (2026-11-18). The 2.x line still gets patches: v2.0.11 on 2026-11-01 [htmx-v4] [gh-releases]. Opinion: new PoCs use 4.x; copy snippets from 4.x docs only, as older tutorials use 2.x names. Vendor the single JS file rather than loading from a CDN at runtime if the demo may run offline.
- templ v0.3.1118 (2026-11-12) [gh-releases]: components written in a templ file and "compiled into performant Go code" [templ]. Type-checked templates and editor support; the cost is a code generation step. Still a v0 version number, so expect occasional breaking changes. Pin the generator with a Go 1.24+ `tool` directive (`go get -tool github.com/a-h/templ/cmd/templ`), which replaces the old `tools.go` workaround [go1.24].

**Avoid:** a separate SPA framework and Node build for a PoC that is forms, tables and a dashboard. If the customer's real front end is React or similar, build the Go side as an API (section 1) instead.

## 3. gRPC, Connect and protobuf tooling

**Default: Connect for Go** (`connectrpc.com/connect`, v2.0.2 on 2026-10-21) with **buf** (v1.76.0, 2026-12-03) [gh-releases]. Connect handlers are ordinary `net/http` handlers mounted on a `ServeMux`; a server accepts the Connect protocol, gRPC and gRPC-Web by default; grpc-go clients work against Connect servers and the reverse; code is generated with `buf` using `protoc-gen-go` and `protoc-gen-connect-go` [connect]. That means one server can serve browser clients, curl (JSON over HTTP) and gRPC clients, which helps demos.

**Alternative:** grpc-go v1.85.0 (2026-10-27) [gh-releases] when the customer's stack is grpc-go, or you need features tied to its server (custom transports, xDS). Still use buf for linting and generation.

**Avoid:** shell scripts around raw `protoc` with hand-managed plugin versions. `buf.gen.yaml` keeps generation reproducible.

## 4. Background workers and job queues

**Default when Postgres is already in the PoC: River** v0.51.2 (2026-11-09) [gh-releases]. Jobs are rows in Postgres; a job inserted in a transaction is visible to workers only after commit, so jobs and data stay consistent; the Go driver is `riverpgxv5` with a pgx pool, with a `database/sql` driver also available; SQLite support is marked experimental; batching, workflows and some concurrency features are in the paid River Pro tier [river]. Still a v0 version.

**Alternatives**

- Temporal Go SDK v1.52.0 (2026-11-24) [gh-releases]: durable workflows, activities and workers [temporal-go]. Locally, `temporal server start-dev` gives a server on `localhost:7233` and a web UI on `localhost:8233` with an in-memory database [temporal-local]. Pick it when the PoC is about long-running, multi-step or human-in-the-loop processes, or the customer already runs Temporal. Heavier to operate than a queue.
- Asynq v0.26.0 (2026-02-03) [gh-releases]: Redis-backed, needs Redis 4.0+, pre-v1 with the README warning that the public API could change before v1.0.0, and some Lua scripts may not work with Redis Cluster [asynq]. Pick it only when Redis is already the PoC's store.

**Avoid:** an in-process goroutine pool or channel as the "queue" for work that must survive a restart or retry. Fine for in-request fan-out (section 8), not for jobs.

## 5. CLI tools and configuration

**Default CLI:** the standard `flag` package for a single command; cobra v1.10.2 (2025-12-04, last push 2026-07-11) for subcommands [gh-releases]. Cobra is the most widely used option (about 45k stars) and is what many Go CLIs follow, so its conventions are familiar to users.

**Alternatives:**
- kong (latest tag v1.17.0, commit 2026-10-30; no GitHub release objects): the CLI is a tree of structs with tags, commands implement `Run(...) error`, help is generated, and the README marks it 1.0 and stable [kong]. Opinion: the least boilerplate for a typed CLI.
- urfave/cli v3.14.0 (2026-10-02) [gh-releases].

**Default config:** read environment variables into a typed struct at startup, either by hand with `os.Getenv` or with caarlos0/env v11.4.2 (2026-11-03) [gh-releases]. This matches the base constitution's `.env` and `.env.example` rule.

**Alternative:** koanf v2.4.1 (2026-10-18) when you need layered config (file, env, flags). Its README contrasts itself with viper: viper "pulls a large number of third party dependencies into the core package" and "forcibly lowercas[es] keys", while koanf keeps keys case-sensitive and parsers pluggable [koanf]. That is koanf's maintainers' view of viper.

**Avoid for small apps:** viper v1.21.0 (2025-09-08) [gh-releases]. It works and is maintained, but brings weight a PoC rarely needs.

## 6. Kubernetes operators and controllers

**Default:** scaffold with Kubebuilder v4.16.0 (2026-09-10) on controller-runtime v0.25.3 (2026-11-16) [gh-releases]. controller-runtime is "a set of go libraries for building Controllers", a Kubebuilder subproject used by both Kubebuilder and Operator SDK. It stays on a v0 major; each Kubernetes minor gets a controller-runtime minor, breaking changes are allowed between minors, and each minor is tested against one client-go minor [controller-runtime].

Advice: keep the `go.mod` pairing that Kubebuilder generates; upgrade controller-runtime and client-go together. Use envtest from the scaffold for tests that need an API server, keeping unit tests offline per the constitution.

**Alternatives:** Operator SDK when the target is OperatorHub or OLM packaging (it builds on controller-runtime [controller-runtime]); plain client-go informers for a very small watcher.

## 7. LLM and AI applications

**Default:** the provider's official Go SDK and, for tools, the official MCP Go SDK.

- Anthropic: `github.com/anthropics/anthropic-sdk-go/v2` v2.18.0 (2026-12-03), Go 1.25+, includes `toolrunner` and `mcp` packages [anthropic-go] [gh-releases].
- OpenAI: `openai-go` v4.1.0 (2026-12-03) [gh-releases].
- Google: `google.golang.org/genai` (repo googleapis/go-genai) v1.80.0 (2026-12-02) [gh-releases].
- MCP: `github.com/modelcontextprotocol/go-sdk` v1.9.0 (2026-11-30), the official SDK, "maintained in collaboration with Google", with a table mapping SDK versions to MCP spec versions; it targets supported Go versions [mcp-go].

**Frameworks, when to use one:**
- Genkit for Go (latest Go tag go/v1.14.0, 2026-10-20) [gh-releases]: flows, tool calling, structured output, many providers, integrates with net/http, chi, Echo and Gin [genkit]. Pick it when you want provider switching plus tracing and a dev UI.
- Eino v0.9.23 (2026-11-09, CloudWeGo/ByteDance) [gh-releases]: not researched in depth.
- LangChainGo v0.1.15 (2026-10-05), community project, active [gh-releases].

Opinion: Eli Bendersky (Go team) presented direct SDKs, LangChainGo and Genkit as trade-offs rather than ranking them: SDKs for minimal dependencies and full control, LangChainGo for switching providers, Genkit for production tooling [go-llm] (2024-09-12, old but still the Go blog's reference). This document's view for a PoC: one provider, direct SDK, your own small tool loop; move to a framework only when a second provider or eval tooling is a requirement.

## 8. Concurrency, context and graceful shutdown

Defaults, all from the standard library or `golang.org/x/sync`:

- Pass `context.Context` as the first argument through every call that does I/O, and derive request contexts from `r.Context()`.
- Root context from `signal.NotifyContext(ctx, os.Interrupt, syscall.SIGTERM)` (Go 1.16+): done when a signal arrives or `stop` is called [signal].
- Run the server and workers in an `errgroup.WithContext` group: the first error cancels the shared context, and `Wait` returns it. `SetLimit` caps concurrency and `TryGo` starts work only if a slot is free [errgroup]. golang.org/x/sync v0.25.0 seen on pkg.go.dev, published 2026-10-15.
- On cancel, call `http.Server.Shutdown(ctxWithTimeout)`; `ListenAndServe` then returns `http.ErrServerClosed`, which is not a failure [net-http].
- `sync.WaitGroup.Go` (Go 1.25+) for fan-out that returns no error [go1.25].
- Go 1.25 made `GOMAXPROCS` respect cgroup CPU limits on Linux, so containers no longer need automaxprocs [go1.25]. Go 1.27 made the goroutine leak profile generally available (`/debug/pprof/goroutineleak`) [go1.27].
- Use `testing/synctest` (GA in Go 1.25) to test timeouts and retries without real sleeps [go1.25].

**Avoid:** goroutines started without an owner that waits for them or a context that stops them; `time.Sleep` in tests.

## 9. Database access and migrations

**Default for Postgres: pgx v5 (v5.11.0, 2026-09-07) with sqlc (v1.31.1, 2026-04-22)** [gh-releases]. The pgx README recommends its native interface when the app targets only PostgreSQL and no other library needs `database/sql`, noting it is faster and supports `LISTEN`/`NOTIFY` and `COPY`; pgx supports Go 1.25+ and PostgreSQL 14+ today [pgx]. sqlc generates type-safe Go from SQL for PostgreSQL, MySQL and SQLite [sqlc], and emits pgx v5 code with `sql_package: "pgx/v5"` [sqlc-pgx]. Opinion: plain SQL plus generated code keeps a PoC easy to read and easy to grow, and River (section 4) shares the same pgx pool.

**Default for SQLite (zero-infrastructure demos):** `database/sql` with `modernc.org/sqlite` (pure Go, no cgo, driver name `sqlite`; v1.64.0 seen on pkg.go.dev, published 2026-12-01) [modernc], so the binary stays static for distroless or scratch. `mattn/go-sqlite3` v1.14.53 (2026-11-05) needs cgo [gh-releases].

**Alternatives:**
- ent v0.14.6 (2026-03-23): schema as Go code, generated typed queries, good for graph-like relations [gh-releases].
- GORM v1.31.2 (2026-06-25): fastest CRUD start if the team knows it; more runtime reflection and less control over SQL [gh-releases].
- bun v1.3.0 (2026-10-03): SQL-first query builder [gh-releases].

**Avoid:** sqlx for new work (last release v1.4.0 on 2024-04-23, last push 2024-08) [gh-releases]; ORM auto-migrate as the only schema history.

**Migrations default: goose** v3.30.2 (2026-11-25) [gh-releases]: SQL files with `-- +goose Up/Down`, optional Go migrations, migrations embedded with `embed` and run from the app as a library, many databases [goose]. Run migrations at startup in a PoC; split into a job later.

**Alternatives:** golang-migrate v4.20.1 (2026-09-09) [gh-releases]; Atlas v1.4.0 (2026-11-17) for declarative schema. Atlas has an Apache 2.0 Community Edition and a Standard build under its own licence; versioned-migration commands such as `migrate lint` and `down`, and objects such as views and triggers, are not in Community Edition [atlas]. Check that before choosing it.

## 10. Project layout, dependency injection and error handling

**Layout default (official Go guidance):** for a server, put commands under `cmd/` and the logic in `internal/`, since "server projects typically won't have packages for export"; `internal/` lets you refactor without breaking anyone [go-layout]. For a single small command, `main.go` at the root is fine. Opinion: start with `cmd/<app>/main.go` and a few packages under `internal/` named by domain (`internal/orders`), not by layer.

**Avoid as a template:** `golang-standards/project-layout`. Its README says it is "NOT an official standard defined by the core Go dev team" [project-layout], and Russ Cox (Go team) objected in 2021 that "the vast majority of packages in the Go ecosystem do not put the importable packages in a pkg subdirectory" [rsc-117]. The repo is still active (last push 2026-04-28) but is not guidance from the Go team.

**DI default: manual wiring in `main`.** Construct dependencies and pass them in through constructors or struct fields. `google/wire` is archived (2025-08-25) and its README says "This project is no longer maintained" [wire]. `uber-go/fx` v1.24.0 (2025-05-13, last push 2025-12-27) [gh-releases] remains an option when an app has many components with start and stop hooks; opinion: not worth it at PoC size.

**Errors:** return errors, wrap with `fmt.Errorf("doing x: %w", err)`, test with `errors.Is` and `errors.As`. Go 1.27's vet printf check flags `%w` used with a pointer to a type whose value type implements `error` [go1.27]. Map errors to HTTP status in one place (handler or middleware), not deep in the domain code.

## 11. Logging and observability

**Logging default: `log/slog`** (standard library since Go 1.21): levels, `TextHandler` and `JSONHandler`, a `Handler` interface for other back ends, and `LogAttrs` for hot paths [go-slog] (post dated 2023-08-22). Use the JSON handler in containers. Echo v5 already logs through slog [echo-v5].

**Observability default: OpenTelemetry Go** v1.48.0 (2026-12-03) [gh-releases]. The OpenTelemetry Go page lists traces, metrics and logs as Stable [otel-go]. Wrap the server and clients with the contrib `otelhttp` instrumentation and add the `otelslog` bridge if logs should flow through OTel. Not verified here: the exact stability level of individual contrib modules and of Go zero-code (eBPF) instrumentation.

**Avoid:** a third-party logger (zap, zerolog, logrus) as the logging API in new code; if one is needed for speed, put it behind a `slog.Handler`.

## 12. Packaging into a container image

**Default:** a multi-stage Dockerfile: build in `golang:1.27`, run with `CGO_ENABLED=0`, copy the binary into `gcr.io/distroless/static-debian13:nonroot`. Docker's own multi-stage example is a Go program built in a `golang` image and copied into `scratch` [docker-multistage]. The distroless README points Go users at `static-debian13` (about 2 MiB), offers `nonroot` and `debug` tags, says unversioned names currently resolve to `-debian13` but will change, so pin the suffix, and says `CMD` must use exec form [distroless]. Opinion: prefer distroless static over scratch because it includes CA certificates, `/etc/passwd` with a nonroot user and tzdata; use scratch only if you add those yourself.

Add BuildKit cache mounts for `/root/.cache/go-build` and `/go/pkg/mod` to speed up rebuilds (standard BuildKit feature; not re-checked for this document).

**Alternative: ko** v0.19.1 (2026-06-29) [gh-releases]. Builds images with `go build` on the host, needs no Docker, produces SBOMs by default and multi-platform images easily; it is a CNCF Sandbox project [ko]. Default base is `cgr.dev/chainguard/static`, overridable with `defaultBaseImage` [ko-config]. Good fit for Kubernetes PoCs (section 6). Not suitable when the app needs cgo or OS packages.

**Hardened bases:** Docker Hardened Images offer minimal, distroless-style images with a free Apache 2.0 Community tier [dhi]; Chainguard's static image is ko's default. Either is a reasonable swap for the distroless base if the customer standardises on one.

**Avoid:** shipping the `golang` build image as the runtime image; running as root; cgo-dependent drivers when the runtime base has no libc.

## Could not verify

- Whether Fiber v3 (fasthttp) supports HTTP/2; its README does not say.
- Huma adapters beyond `humago` and `humachi`; the README names only those.
- Genkit for Go's formal stability level (beta or GA); the getting-started page links to a stability page that was not read.
- The controller-runtime README mentions v0.26 requiring Go 1.27, but the latest published release is v0.25.3; v0.26 may be unreleased.
- Minimum Go version for the Temporal Go SDK; its quickstart says only that tutorials used Go 1.18.
- Whether htmx 2.x has a published end-of-support date; it still received a patch (2.0.11) on 2026-11-01.
- OpenTelemetry Go logs listed as Stable was read from the docs page as stated; per-module contrib stability was not checked.
- ogen and Eino were version-checked but not researched in depth.
- pkg.go.dev flagged both `golang.org/x/sync` v0.25.0 and `modernc.org/sqlite` v1.64.0 as possibly not the latest version; a newer version may exist.
- The Docker Go language guide URLs returned 404 on the check date, so Docker's multi-stage build page is cited instead.

## Sources

All checked 2026-12-04.

- [go-release] Go release history: https://go.dev/doc/devel/release
- [go1.27] Go 1.27 release notes: https://go.dev/doc/go1.27
- [go1.25] Go 1.25 release notes: https://go.dev/doc/go1.25
- [go1.24] Go 1.24 release notes: https://go.dev/doc/go1.24
- [go-routing] Routing Enhancements for Go 1.22 (2024-02-13): https://go.dev/blog/routing-enhancements
- [go-layout] Organizing a Go module: https://go.dev/doc/modules/layout
- [go-slog] Structured Logging with slog (2023-08-22): https://go.dev/blog/slog
- [go-llm] Building LLM-powered applications in Go (2024-09-12): https://go.dev/blog/llmpowered
- [net-http] net/http package docs: https://pkg.go.dev/net/http#Server.Shutdown
- [signal] os/signal NotifyContext: https://pkg.go.dev/os/signal#NotifyContext
- [errgroup] errgroup: https://pkg.go.dev/golang.org/x/sync/errgroup
- [project-layout] golang-standards/project-layout: https://github.com/golang-standards/project-layout
- [rsc-117] Russ Cox, project-layout issue 117 (2021-04-09): https://github.com/golang-standards/project-layout/issues/117
- [wire] google/wire: https://github.com/google/wire
- [echo-v5] Echo v5.0.0 release: https://github.com/labstack/echo/releases/tag/v5.0.0
- [fiber] Fiber: https://github.com/gofiber/fiber
- [huma-site] Huma: https://huma.rocks/
- [huma-gh] Huma repository: https://github.com/danielgtaylor/huma
- [oapi-codegen] oapi-codegen: https://github.com/oapi-codegen/oapi-codegen
- [templ] templ guide: https://templ.guide/
- [htmx-v4] htmx v4.0.0 release: https://github.com/bigskysoftware/htmx/releases/tag/v4.0.0
- [connect] Connect for Go getting started: https://connectrpc.com/docs/go/getting-started/
- [river] River docs: https://riverqueue.com/docs
- [asynq] Asynq: https://github.com/hibiken/asynq
- [temporal-go] Temporal Go SDK: https://docs.temporal.io/develop/go
- [temporal-local] Temporal local setup for Go: https://docs.temporal.io/develop/go/set-up-your-local-go
- [kong] kong: https://github.com/alecthomas/kong
- [koanf] koanf: https://github.com/knadh/koanf
- [controller-runtime] controller-runtime: https://github.com/kubernetes-sigs/controller-runtime
- [anthropic-go] Anthropic Go SDK: https://github.com/anthropics/anthropic-sdk-go
- [mcp-go] MCP Go SDK: https://github.com/modelcontextprotocol/go-sdk
- [genkit] Genkit for Go: https://genkit.dev/docs/get-started/?lang=go
- [pgx] pgx: https://github.com/jackc/pgx
- [sqlc] sqlc docs: https://docs.sqlc.dev/en/latest/
- [sqlc-pgx] sqlc with pgx: https://docs.sqlc.dev/en/latest/guides/using-go-and-pgx.html
- [modernc] modernc.org/sqlite: https://pkg.go.dev/modernc.org/sqlite
- [goose] goose: https://github.com/pressly/goose
- [atlas] Atlas Community Edition: https://atlasgo.io/community-edition
- [otel-go] OpenTelemetry Go: https://opentelemetry.io/docs/languages/go/
- [docker-multistage] Docker multi-stage builds: https://docs.docker.com/build/building/multi-stage/
- [distroless] distroless: https://github.com/GoogleContainerTools/distroless
- [ko] ko: https://ko.build/
- [ko-config] ko configuration: https://ko.build/configuration/
- [dhi] Docker Hardened Images: https://docs.docker.com/dhi/
- [gh-releases] Latest release tag, date, archive flag and last push for each repository named above, read from the GitHub REST API (`/repos/<owner>/<repo>/releases/latest` and `/repos/<owner>/<repo>`), for example https://api.github.com/repos/go-chi/chi/releases/latest
