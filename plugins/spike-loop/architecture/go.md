# Architecture guide: Go

Checked: 2026-12-04
Evidence: https://github.com/krisfoster/poc-loop/blob/main/docs/architecture/research/go.md

What to build a Go PoC with, by kind of job. Tooling and tests are in the constitution, not here. Datastores are in `datastores.md`, and how the PoC runs (Compose, containers, Kubernetes) is in `running.md`.

How to use it:

- If the customer already runs something for this job and the PoC is meant to prove something about it, use theirs.
- Otherwise take the default. Pick an alternative only when its "when" condition holds, and say which one.
- Pick the simplest shape that answers the PoC's question. Leave out anything the question does not need.
- Versions and licences change. If `Checked:` is more than 6 months old, or a choice depends on a version, a licence or whether a project is maintained, check it with `/spike-loop:poc-research` first.

## Choices

| Job | Default | Alternatives (when) | Avoid |
|---|---|---|---|
| Go version | Go 1.27 | Go 1.26 (still supported) | Unsupported releases |
| HTTP/REST API | `net/http` with the Go 1.22 `ServeMux` patterns (`GET /items/{id}`) and plain middleware | chi (grouped middleware); Huma (an OpenAPI document generated from Go types); oapi-codegen or ogen (the customer hands over a spec); Echo v5 (the team uses Echo) | Fiber (not `net/http`); gorilla/mux for new work; Echo v4 (support ends 2026-12-31) |
| Web app with server-rendered pages | `html/template` with `embed`, adding htmx 2.x where a page needs partial updates | templ (type-checked components) | A JavaScript SPA build for forms and tables; mixing htmx 2.x and 4.x examples (4.x renamed attributes) |
| gRPC | Connect (`connectrpc.com/connect`) generated with buf | grpc-go (the customer's stack is grpc-go) | Hand-run `protoc` scripts |
| Background jobs | River on Postgres (enqueue in the same transaction as the data) | Temporal (long multi-step or human-in-the-loop work); Asynq (Valkey or Redis is already the store) | Goroutine "queues" for work that must survive a restart |
| CLI tool | `flag` for one command, cobra for subcommands | kong (struct-tag CLI); urfave/cli v3 | viper unless its many config sources are needed |
| Config | Environment variables read into a struct at startup (`os.Getenv` or caarlos0/env) | koanf (layered files, environment and flags) | viper for a small app |
| Kubernetes operator | Kubebuilder scaffold on controller-runtime | Operator SDK (OLM packaging); client-go informers (tiny watcher) | Mixing controller-runtime and client-go versions it was not tested with |
| LLM app or agent | The vendor's Go SDK (`anthropic-sdk-go`, `openai-go`, `go-genai`) and the official MCP Go SDK | Genkit for Go (switch providers, tracing, dev UI); LangChainGo | A framework for one provider and one call loop |
| Database access | pgx v5 with sqlc for Postgres; `database/sql` with `modernc.org/sqlite` (no cgo) for SQLite | ent (graph-like schema); GORM (CRUD, team knows it); bun | sqlx for new work (unmaintained since 2024) |
| Migrations | goose, embedded and run at startup | golang-migrate; Atlas (check what its free edition leaves out) | ORM auto-migrate as the only schema history |
| Dependency wiring | By hand in `main` | uber-go/fx (many components with start and stop hooks) | google/wire (archived) |
| Logging and tracing | `log/slog` JSON handler | OpenTelemetry Go with `otelhttp` and the `otelslog` bridge, when the PoC spans services or observability is being evaluated | zap, zerolog or logrus as the logging API in new code |
| Container image | Multi-stage, `CGO_ENABLED=0`, `gcr.io/distroless/static-debian13:nonroot` | ko (no Dockerfile, SBOM by default); a Docker Hardened Image base | The `golang` image at run time; unpinned distroless names; running as root |

## Structure

- `cmd/<app>/main.go` plus packages under `internal/` named by domain (`internal/orders`), not by layer. A single small command can keep `main.go` at the root. Do not copy `golang-standards/project-layout`: it is not Go team guidance.
- Pass `context.Context` first through every call that does I/O. Start from `signal.NotifyContext`, run the server and workers in an `errgroup`, and call `http.Server.Shutdown` on cancel.
- Return errors wrapped with `fmt.Errorf("doing x: %w", err)`, test them with `errors.Is` and `errors.As`, and map them to HTTP status in one place.
- Every goroutine has an owner that waits for it and a context that stops it. Test timeouts with `testing/synctest`, not `time.Sleep`.
