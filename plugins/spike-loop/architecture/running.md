# Architecture guide: shape and running

Checked: 2026-12-04
Evidence: https://github.com/krisfoster/poc-loop/blob/main/docs/architecture/research/architecture.md

How a PoC is shaped, packaged and run, for any language: one service or several, caching, messaging, containers, Compose, Kubernetes, configuration, observability, API design, security and CI.

How to use it:

- Start from the default in each row. Move on only when a "move on when" signal is actually present, and say which one.
- If the customer's platform is part of what the PoC proves (their Kubernetes, their cloud, their broker), use theirs.
- Pick the simplest shape that answers the PoC's question. Leave out anything the question does not need.
- Versions and licences change. If `Checked:` is more than 6 months old, or a choice depends on a version, a licence or whether a project is maintained, check it with `/spike-loop:poc-research` first.

## Choices

| Topic | Default | Move on when | To what |
|---|---|---|---|
| Application shape | One deployable, split into modules inside one process. A worker from the same code (same image, another command) is not a split | A part needs very different scaling, its own release schedule or team, another language, or a security boundary | Split out one service at a time along an existing module boundary |
| Caching | No cache. HTTP `Cache-Control` and `ETag` for static or public responses | A measured latency or load problem on a read-heavy path | An in-process cache (one instance), then Valkey with cache-aside and TTLs (several instances) |
| Messaging | Synchronous calls, or a database-backed job queue | Work must survive restarts and be retried, several consumers need the same events, or producers and consumers are separate services | NATS JetStream or RabbitMQ; Kafka only when the customer runs it or streaming is the point; an outbox table and idempotent consumers |
| Container image | Multi-stage build, a Docker Hardened Image or distroless runtime, non-root, pinned tags, `.dockerignore`, `docker build --check` | Handing the image to a security-conscious customer or a registry | SBOM and provenance attestations, signing, image scanning in CI |
| Running locally | `compose.yaml` at the repo root: healthchecks, `depends_on` with `condition: service_healthy`, profiles for optional services, `watch` for reload | Several repos or teams share the stack; tests need real dependencies | Compose `include`; Testcontainers in integration tests; dev containers for a shared editor setup |
| Deployment target | Docker Compose on one host | More than one host, rolling updates, self-healing or autoscaling, or the customer runs Kubernetes | A managed container service (Cloud Run, ECS with Fargate or Express Mode, Azure Container Apps), or Kubernetes: kind locally, k3s on one small server, EKS, GKE or AKS where the customer already is |
| Kubernetes packaging | Plain manifests with Kustomize overlays | An installable, configurable package is needed | A Helm 4 chart |
| Config and secrets | Environment variables; `.env.example` committed, `.env` ignored; secrets injected at run time (for example `op run`) | A shared or cloud environment, rotation or audit | The cloud's secret manager; External Secrets Operator or SOPS on Kubernetes |
| Observability | Structured JSON logs to stdout; `/healthz` (alive) and `/readyz` (dependencies reachable) | Several services, or observability is being evaluated | OpenTelemetry over OTLP, with `grafana/otel-lgtm` in a Compose profile locally |
| API design | REST and JSON with an OpenAPI document, RFC 9457 problem details for errors, cursor pagination | Strict internal contracts or streaming between services; clients that need flexible queries | gRPC or Connect internally; GraphQL only when the customer uses it |
| Security | No home-made auth: OIDC through the customer's identity provider, or a Keycloak container for demos. Least-privilege containers | Real users or real data | A managed identity provider with MFA, TLS everywhere, a secret manager, regular scanning |
| CI | GitHub Actions: lint, test, build and push the image, every action pinned to a commit SHA, minimal `GITHUB_TOKEN` permissions | Deploying from CI | OIDC to the cloud instead of stored keys; signed images; environment protection rules |

## Avoid

- Splitting into services before the domain is understood, and several services sharing one database.
- Writing state to a container's local filesystem.
- Bitnami images and charts from `docker.io/bitnami` (moved to an unsupported namespace in 2025).
- AWS App Runner for new work (closed to new customers since 2026-04-30).
- Jaeger v1 (end of life); Helm 3 for new charts (security fixes only until 2027-02-10).
- `latest` tags, running as root, secrets in image layers or Compose files, and the obsolete top-level `version:` key in Compose.
- A liveness check that tests the database: an outage then restarts every instance.
- Third-party GitHub Actions pinned to a tag rather than a commit SHA.
