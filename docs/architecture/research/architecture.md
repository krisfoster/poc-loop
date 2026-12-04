# Architecture and deployment research for Spike Loop PoCs

Checked: 2026-12-04. Scope: cross-cutting architecture and deployment choices for proof-of-concept apps in Python, Node/TypeScript or Go that run locally first and are handed to a customer or teammate. Per-language frameworks and datastore choice are covered elsewhere.

How to read this: "Default" is the recommendation for a PoC that may grow. "Move on when" lists the signals that justify the next option. Every claim has a source in the list at the end, referenced as [S1], [S2] and so on. Statements marked "Opinion" are judgement calls, with the owner named. Where a version or date could not be confirmed from a primary source, the text says so.

## Summary

| Topic | PoC default | Move on when | To what |
|---|---|---|---|
| Application shape | One deployable, organised as a modular monolith; twelve-factor basics | Parts need independent scaling, release cadence or ownership by separate teams, or a hard isolation boundary | Split out one service at a time along an existing module boundary |
| Caching | No cache. Add HTTP cache headers for static or public responses | Measured latency or load problem on a read-heavy path | In-process cache (single instance), then Valkey or Redis with cache-aside and TTLs (several instances) |
| Messaging and async | Do the work synchronously, or use a simple in-process or database-backed job queue | Work must survive restarts, be retried, or fan out to other services | NATS (JetStream) or RabbitMQ for queues; Kafka (KRaft) or NATS JetStream streams only for high-volume event streams or replay, Redpanda only when the customer already runs it; outbox plus idempotent consumers |
| Containers | Multi-stage Dockerfile, hardened or distroless runtime base (Docker Hardened Images, distroless or Chainguard), non-root, `docker build --check` | Handing over to a security-conscious customer or shipping to a registry | Add SBOM and provenance attestations, signing, image scanning in CI |
| Local dev and running | Docker Compose with healthchecks, `depends_on: condition: service_healthy`, profiles and `watch` | Several repos or teams share the stack; need tests against real dependencies | Compose `include`; Testcontainers for integration tests; dev containers for a shared editor setup |
| Deployment target | Docker Compose on one host | Need self-healing across hosts, rolling updates, autoscaling, or the customer runs Kubernetes | Managed container service (Cloud Run, ECS Express Mode or Fargate, Azure Container Apps), or Kubernetes (kind or k3d locally; EKS, GKE or AKS managed) |
| Kubernetes packaging | Plain manifests plus Kustomize overlays | Need to distribute an installable, parameterised package | Helm 4 chart |
| Config and secrets | Environment variables; `.env.example` committed, `.env` gitignored; secrets injected at run time (for example `op run`) | Shared environments, rotation, audit | Cloud secret manager; External Secrets Operator or SOPS for Kubernetes and GitOps |
| Observability | OpenTelemetry SDK, OTLP export to `grafana/otel-lgtm` locally; structured logs to stdout; `/healthz` and `/readyz` | Multi-service traces, production SLOs, retention needs | OTel Collector in front of a managed backend or self-run Jaeger v2, Prometheus, Loki, Tempo |
| API design | REST with JSON, OpenAPI document, RFC 9457 errors, cursor pagination | Internal service-to-service calls with strict contracts or streaming; clients needing flexible graph queries | gRPC internally; GraphQL for client-driven aggregation |
| Security basics | No home-made auth. OIDC via a managed IdP or a local Keycloak container; least-privilege containers; dependency and image scanning | Real users or data | Managed IdP with MFA, TLS everywhere, secrets manager, regular scanning |
| CI/CD | GitHub Actions: lint, test, `docker/build-push-action` with cache, push to a registry; actions pinned to commit SHAs; minimal `GITHUB_TOKEN` permissions | Deploying from CI | OIDC to the cloud provider instead of stored keys; signed images and attestations; environment protection rules |

## 1. Application shape

**Default: one deployable unit, structured as a modular monolith.** Keep code split into modules with clear interfaces (for example `orders`, `billing`, `api`) inside one process and one repository. A PoC has one or two authors and a short life, so the costs of microservices (network calls, distributed tracing, separate deploys, data consistency across services) buy nothing yet.

- Opinion (Martin Fowler, 2015, old but still widely cited): start with a monolith and split only once the boundaries are understood, because getting service boundaries wrong is expensive to undo [S1].
- Opinion (Sam Newman, microservices author): microservices should be adopted for a specific reason such as independent deployability, not as a default [S2].

**Signals to split one piece out:**
- A component needs to scale very differently from the rest (for example a CPU-heavy worker).
- A different team will own and release it on its own schedule.
- It needs a different runtime or language (for example a Python ML model behind a Go API).
- A security or blast-radius boundary is required (for example handling payment data).

Split along an existing module boundary, one service at a time. Running a separate worker process from the same codebase (same image, different command) is often enough and is not a microservice split.

**Twelve-factor today.** The twelve factors are still the baseline checklist for anything that will run in a container: config in the environment, backing services as attached resources, stateless processes, port binding, disposability (fast start, graceful shutdown on SIGTERM), dev/prod parity, logs as event streams [S3]. The 12factor.net page itself says "Last updated 2017" [S3]. Heroku open-sourced the methodology in November 2024 and a community effort is revising it, including modernising the logs factor towards telemetry, but no revised version had been published on the site when checked [S4][S5]. Treat the original twelve as current and add: health endpoints, OpenTelemetry, and image provenance.

**Avoid:** splitting into services before the domain is understood; shared databases between "services" (you get the costs of both shapes); writing state to the local filesystem of a container.

## 2. Caching

**Default: do not cache in a PoC unless there is a measured problem.** Caching adds invalidation bugs and a second place for data to be wrong. The one cheap exception is HTTP caching for static assets and public, rarely changing responses: set `Cache-Control` (for example `max-age` plus `immutable` for fingerprinted assets) and `ETag` for revalidation, as defined in RFC 9111 [S6][S7].

**When you do need a cache:**

| Option | Use when | Notes |
|---|---|---|
| In-process (a map or LRU in the app) | Single instance; data can be slightly stale; small working set | Fastest; lost on restart; each instance has its own copy, so it breaks consistency once you scale out |
| Valkey or Redis | More than one instance, shared sessions, rate limits, or cache that must survive app restarts | Adds a service to Compose; set memory limit and eviction policy |
| CDN / HTTP cache | Public, cacheable GET responses and static assets | Free to add via headers; purge or version URLs to invalidate |

**Patterns.** Cache-aside (lazy loading: read cache, on miss read the database and populate) is the usual default because only requested data is cached and a cache outage degrades to slower reads. Write-through (write cache and database together) keeps the cache fresh but caches data that may never be read. Always set a TTL, even with write-through, so mistakes heal themselves; add jitter to TTLs to avoid many keys expiring at once [S8].

**Invalidation.** Prefer short TTLs plus delete-on-write for the affected keys over trying to update cached values in place. Version keys (for example `user:v2:123`) when the cached shape changes.

**When not to cache:** data that must be strongly consistent (balances, inventory at checkout), per-user data with low reuse, anything the database already serves quickly with an index.

**Maturity and licences.**
- Redis moved from BSD to the non-open-source SSPL/RSAL licences in March 2024, then added AGPLv3 as an option from Redis 8 (May 2025) [S9][S10].
- Valkey is the Linux Foundation fork under BSD-3. Valkey 9.1 was announced on 2026-05-19 and Valkey 9.2 reached general availability on 2026-11-19, according to Linux Foundation press releases [S11][S12]. I did not check the valkey.io changelog directly.
- Recommendation (opinion, this document): use the Valkey image for new PoCs. It speaks the Redis protocol, so standard Redis clients work, and the BSD licence avoids AGPL questions when a customer takes the code further. If the customer already standardises on Redis, use Redis.

## 3. Messaging and async work

**Default: synchronous calls, or a simple job queue.** Many PoCs do not need a broker. If background work is needed, start with the language's in-process task mechanism or a database-backed job queue, so there is one less service to run. Datastore-specific queue libraries are covered in the per-language research.

**Move to a broker when** work must survive restarts and be retried, several consumers need the same events, or producers and consumers are separate services.

| Kind | What it is | Options | Pick when |
|---|---|---|---|
| Work queue | Each message processed by one consumer, acknowledged, retried | RabbitMQ (quorum queues), NATS JetStream work-queue streams, SQS, Azure Service Bus, Google Pub/Sub | Background jobs, task distribution |
| Pub/sub | Each subscriber gets a copy | NATS core or JetStream, RabbitMQ fanout/topic exchanges, SNS, Google Pub/Sub | Notifications, cache invalidation, fan-out |
| Log / stream | Durable, ordered, replayable log, consumers track offsets | Kafka, Redpanda, NATS JetStream streams, RabbitMQ streams, Kinesis | Event sourcing, analytics pipelines, replay, very high volume |

**Opinion (this document):** for a PoC that may grow, NATS with JetStream is the lightest single binary that covers queue, pub/sub and stream semantics; RabbitMQ is the safer choice when the customer already runs it or needs AMQP. Reach for Kafka only when the customer runs it or the PoC is about streaming. Locally, Kafka in KRaft mode is now a single container without ZooKeeper.

**Maturity signals (checked 2026-12-04):**
- Kafka 4.0 (March 2025) removed ZooKeeper; KRaft is the only mode. Queues for Kafka (share groups, KIP-932) were preview in 4.1 and production-ready in 4.2 (announcement published early 2026); 4.2.1 is a bugfix release and 4.3 upgrade docs exist [S13][S14][S15].
- RabbitMQ 4.2 made quorum queues the only replicated durable queue type on AWS's managed offering, added message priorities for quorum queues and SQL filter expressions for streams; Khepri is the default metadata store. A 4.3.x series is also out [S16][S17]. I could not open the final 4.2.0 GA notes, so the feature list comes from AWS docs and release-candidate notes.
- NATS server 2.12 (September 2025) is end of life; 2.14 (2026-04-30) is maintained and 2.15 (2026-09-17) is the latest line; 2.13 was skipped [S18].
- Redpanda Community Edition is source-available, not open source. Current docs describe the Redpanda Community Edition License: free up to 50 cores per organisation and no offering it as a commercial streaming service [S19]. Check this before handing a PoC to a customer who might resell it. The datastore research (`databases.md`, section 9) found the licence dated 2026-11-05 and the GitHub repository archived, so do not pick Redpanda for new work unless the customer already uses it.

**Outbox pattern.** If a service must update its database and publish a message, write the message to an outbox table in the same transaction and have a relay publish it. Messages are then sent if and only if the transaction commits [S20]. The relay can publish duplicates, so consumers must be idempotent [S20].

**Idempotency.** Every consumer should tolerate the same message twice: record processed message IDs, or make the operation naturally idempotent (upserts). For HTTP APIs that create things, accept an `Idempotency-Key` header and store the result keyed by it, as Stripe does [S21]. An IETF draft standardises that header; I did not confirm its current draft status.

**Avoid:** dual writes (database commit then publish, with no outbox); relying on exactly-once delivery claims end to end; Kafka for a few messages a minute.

## 4. Containers

**Default Dockerfile shape:**
1. Multi-stage build: a build stage with the full toolchain, a runtime stage with only the app and its runtime dependencies [S22].
2. Runtime base: a minimal, maintained image. Options:
   - **Docker Hardened Images (DHI).** Made free under Apache 2.0 for the whole catalogue (over 1,000 images) on 2025-12-17 [S23][S24]. Non-root by default, minimal distroless runtime variants plus dev variants, Debian and Alpine bases, signed SBOMs, VEX statements, SLSA Build Level 3 provenance and signatures on every image [S25]. Paid Select and Enterprise tiers add FIPS/STIG variants, CVE fix SLAs and customisation [S25].
   - **Google distroless.** Based on Debian 13 (trixie); `static`, `base`, `cc`, `python3`, `nodejs22/24/26`, `java*` images; `nonroot` and `debug` tags; signed keyless with cosign. Tags other than the documented ones are deprecated [S26].
   - **Chainguard Containers.** The free tier gives the `:latest` (and sometimes `:latest-dev`) tag only, with no SLA; version tags need a paid plan [S27][S28]. That makes the free tier awkward for reproducible PoCs unless you pin by digest.
   - **Debian slim vs Alpine.** Debian slim uses glibc, so prebuilt Python wheels and Node native modules work; Alpine uses musl, which can break or slow builds of native dependencies. Opinion (this document): prefer a hardened or distroless Debian-based image; use Alpine only when the stack is known to work on musl (Go static binaries work on either, or on `scratch`/`static`).
3. Non-root: `USER` with a numeric UID; DHI and distroless `nonroot` already do this [S25][S26].
4. `HEALTHCHECK` in the Dockerfile or `healthcheck:` in Compose, calling the app's health endpoint. Distroless and hardened runtime images have no shell or curl, so use a small health binary or a language-native check command, or rely on Kubernetes probes in clusters.
5. Pin base images by tag and digest for reproducibility; let Dependabot or Renovate update them.
6. Use a `.dockerignore` so `.env`, `.git` and local build output never enter the build context.

**Linting.** `docker build --check .` runs BuildKit's build checks (Dockerfile 1.8, Buildx 0.15.0 or later); add `# check=error=true` to fail the build on violations [S29]. Hadolint is still widely used and adds shell (ShellCheck) checks inside `RUN`; I did not verify its current release status.

**SBOMs, provenance and signing.** BuildKit adds minimal (`mode=min`) provenance attestations by default; SBOM attestations are opt-in with `--sbom=true`; `--provenance=mode=max` records more detail [S30]. The `docker` driver needs the containerd image store for attestations [S30]; Docker Engine 29 made the containerd store the default on fresh installs (upgraded hosts keep overlay2 until switched) [S31]. Sign pushed images with cosign (Sigstore keyless in CI) or rely on registry-native signing. Opinion: for a PoC, `--sbom=true --provenance=mode=max` on CI builds is the cheap step; signing matters once the image goes to a customer registry.

**Avoid:**
- Bitnami images and charts from `docker.io/bitnami`: Broadcom moved the free catalogue to the unsupported `bitnamilegacy` namespace from 2025-08-28, which broke many charts and Compose files [S32][S33].
- `latest` tags in anything you hand over.
- Running as root, baking secrets into layers (including via `ARG`), and single-stage images with compilers in production.

## 5. Local development and running

**Default: Docker Compose.** One `compose.yaml` at the repo root that starts the app and every backing service with one command.

Current Compose state (checked 2026-12-04): the supported CLI lines are Compose v2 and Compose v5, both implementing the Compose Specification. v5 (2025) skipped v3/v4 to avoid confusion with the old file-format versions; it adds an official Go SDK and delegates builds to Bake, but is otherwise functionally the same as v2 [S34][S35]. The latest release on GitHub is v5.8.1 (27 November 2026); v5.8.0 added scheduled jobs (top-level `jobs:`, needs Docker Engine 29.10 or later with the jobs extension) [S36]. Do not write the obsolete top-level `version:` key.

Features to use:
- **Healthchecks and `depends_on` with `condition: service_healthy`**, so the app starts only after the database is ready; `service_completed_successfully` for one-off migration or seed jobs; `restart: true` to restart dependents when a dependency restarts [S37].
- **Profiles** to keep optional services (observability stack, admin UIs, load generators) off by default: `docker compose --profile observability up` [S38].
- **Watch** (`develop.watch` with `sync`, `rebuild`, `sync+restart`; run `docker compose up --watch`) for hot reload without bind-mounting everything. Only works for services built from local source; the image needs `stat`, `mkdir`, `rmdir`, and the container user needs write access to the target path [S39]. Note the conflict with distroless runtime images: use a dev build target for watch.
- **`include`** to pull in another Compose file or shared stack, including from Git or OCI sources [S40].
- **`models`** top-level element and provider services exist for AI model dependencies (Compose 2.36.0 or later for provider services) [S41]. Only relevant if the PoC uses local models.
- `docker compose up --wait` blocks until services are healthy, useful in scripts and CI [S36].

**Testcontainers for integration tests.** Libraries for Python, Node and Go start real dependencies in containers from test code and tear them down after. Use these rather than mocks for database and broker tests. Docker acquired AtomicJar, the company behind Testcontainers, in December 2023 and said the open-source licences continue [S42]. I did not verify current library versions.

**Dev containers.** The Dev Container Specification (`devcontainer.json`) gives a reproducible editor environment in VS Code, JetBrains, Codespaces and others [S43]. Opinion: optional for a PoC; worth adding when the receiving team uses Codespaces or the toolchain is hard to install.

## 6. Deployment targets

**Default: Docker Compose on one host** (a laptop, a VM, or the customer's dev box). For a PoC demo or pilot this is enough when there is a single host, downtime during redeploys is acceptable, and scale fits one machine.

**Move on when:** you need more than one host, zero-downtime rolling updates, self-healing across machines, autoscaling, or the customer's platform is Kubernetes.

**Simpler managed container platforms (often the right next step):**

| Platform | Notes |
|---|---|
| Google Cloud Run | Run a container, scale to zero, HTTP or jobs [S44] |
| AWS ECS with Fargate; ECS Express Mode | Express Mode (launched 2025-11-21) creates the ECS service, ALB, autoscaling and a URL from one image, at no extra charge; custom task definitions supported from July 2026 [S45][S46] |
| AWS App Runner | **Avoid for new work.** Closed to new customers from 2026-04-30; existing customers continue but no new features; AWS recommends ECS Express Mode [S47] |
| Azure Container Apps | Managed, Kubernetes-based (KEDA, Dapr) without cluster management [S48] |
| Fly.io, Railway, Render | Developer platforms that deploy a Dockerfile quickly; good for demos; check the customer's procurement rules [S49][S50][S51] |

**Kubernetes locally and for small setups:**

| Tool | What it is | Pick when |
|---|---|---|
| kind | Kubernetes nodes as Docker containers; v0.33.0 defaults to Kubernetes v1.37.0 [S52] | Default for local testing and CI; multi-node |
| Docker Desktop Kubernetes | Now offers a kind-based provisioner (multi-node, choose version) besides the older single-node kubeadm one [S53] | You already run Docker Desktop and want a click-to-enable cluster |
| k3d / k3s | k3s is a lightweight CNCF-sandbox-candidate distribution; k3s 1.36 and 1.37 lines released in 2026 [S54]; k3d runs k3s in Docker | Small edge or single-VM installs (k3s); fast local clusters (k3d). I could not confirm a 2026 k3d release, so check its activity before relying on it |
| minikube | VM or container based local cluster with add-ons [S55] | Need a VM driver or minikube's add-ons; versions not checked |
| MicroK8s | Canonical's snap-packaged Kubernetes [S56] | Ubuntu hosts; versions not checked |
| k0s | Single-binary distribution [S57] | Small bare-metal or VM clusters; versions not checked |
| Talos Linux | Immutable, API-managed OS for Kubernetes [S58] | Production-like on-prem clusters; overkill for a PoC |

Opinion (this document): kind for local and CI, k3s for a single small server. Do not hand over a PoC that only works on one local distribution's quirks (for example k3s's bundled Traefik ingress or local-path storage) without saying so.

**Managed Kubernetes:** EKS, GKE and AKS all track upstream minors with some lag. Upstream status on 2026-12-04: supported minors are 1.37 (latest patch 1.37.3, EOL 2027-10-28), 1.36 and 1.35; 1.38 is upcoming [S59]. Opinion: GKE Autopilot is the lowest operational effort of the three; EKS fits AWS-centred customers; AKS fits Azure-centred ones. Choose by where the customer already is.

**Helm vs Kustomize.** Kustomize is built into `kubectl` (`kubectl apply -k`) and patches plain YAML per environment; Helm is a templating package manager with releases and rollback. Helm 4.0.0 shipped on 2025-11-12 with server-side apply by default for new installs and a WebAssembly plugin system; Helm 3 gets security patches until 2027-02-10 [S60][S61]. Opinion: Kustomize for a PoC's own manifests; Helm 4 when you need to ship an installable chart or consume third-party charts.

## 7. Configuration and secrets

**Default:**
- All config from environment variables (twelve-factor) with sensible defaults in code [S3].
- Commit `.env.example` with every variable and a dummy value; gitignore `.env`. Compose reads `.env` for interpolation and `env_file:` for container environment.
- Secrets never in images, never in Compose files, never in Git. For local runs, inject them at run time from a password manager (this repo's convention is 1Password references with `op run`). Compose `secrets:` mounts files at `/run/secrets/<name>`, which keeps them out of `docker inspect` output.

**Move on when** the PoC runs in a shared or cloud environment: use the provider's secret manager (AWS Secrets Manager, Google Secret Manager, Azure Key Vault) and the platform's native integration (Cloud Run, ECS and Container Apps can all inject secrets as environment variables or files). In GitHub Actions, prefer OIDC federation to stored cloud keys [S62].

**Kubernetes:**
- **External Secrets Operator (ESO)** syncs secrets from external managers into Kubernetes Secrets. Maintenance signal: releases were paused on 2025-08-13 because of maintainer shortage [S63]; releases have since resumed (v2.14.0 on 23 October and v2.15.0 on 10 November, year shown by context as 2026) [S64]. Opinion: usable again, but watch project health.
- **SOPS** (CNCF sandbox since 2023, MPL-2.0) encrypts values in YAML, JSON or ENV files with age, cloud KMS or PGP, so encrypted secrets can live in Git; the docs recommend age over PGP [S65][S66].

**Avoid:** committing `.env`; printing config at startup; long-lived cloud keys in CI secrets when OIDC is available.

## 8. Observability

**Default: OpenTelemetry for traces, metrics and logs, exported over OTLP.** OpenTelemetry graduated in CNCF in May 2026 [S67]. Spec status: tracing, metrics and logs (bridge API, SDK, protocol) are stable; profiles are in development (public alpha announced March 2026) [S68]. Use the language SDK plus auto-instrumentation for the web framework, database and HTTP client; configure with standard `OTEL_*` environment variables (`OTEL_SERVICE_NAME`, `OTEL_EXPORTER_OTLP_ENDPOINT`) so the receiving team can point it elsewhere without code changes.

**Local stack:** `grafana/otel-lgtm` is a single container with the OpenTelemetry Collector, Prometheus, Tempo, Loki, Pyroscope and Grafana [S69][S70]. Put it behind a Compose profile. It is built for development and demos, not production [S70]. Alternative: Jaeger v2 for traces only; Jaeger v2 is built on the OpenTelemetry Collector and Jaeger v1 reached end of life on 2025-12-31 [S71][S72].

**Logs:** structured JSON to stdout, one event per line, with trace and span IDs added by the OTel logging bridge so logs and traces correlate. Let the platform collect stdout (twelve-factor logs) [S3].

**Health endpoints:** separate liveness (`/healthz` or `/livez`: process is alive, no dependency checks) from readiness (`/readyz`: can serve traffic, dependencies reachable). Kubernetes uses liveness to restart, readiness to route traffic, and startup probes for slow starters; a liveness probe that checks the database causes restart storms during a database outage [S73]. The same readiness endpoint serves Compose healthchecks.

**Move on when** there is more than one service in production or retention and alerting matter: run an OTel Collector as the single export point and send to a managed backend or self-run Prometheus, Loki and Tempo or Jaeger v2.

**Avoid:** vendor-specific agents in the app code; logging secrets or full request bodies; Jaeger v1 images.

## 9. API design

**Default: REST over HTTP with JSON, described by an OpenAPI document.**
- OpenAPI 3.1 aligns with JSON Schema [S74]; whether to write it first or generate it from code is a preference. Opinion (this document): for a PoC, generate from code annotations where the framework supports it (FastAPI, Huma, NestJS and similar), and commit the generated file so the customer has a contract. Write it first when another team is building a client in parallel. I did not check whether OpenAPI 3.2 tooling support is mature enough to recommend.
- **Errors:** RFC 9457 Problem Details (July 2023, obsoletes RFC 7807), media type `application/problem+json`, members `type`, `status`, `title`, `detail`, `instance`, plus extensions such as a list of field errors [S75].
- **Pagination:** cursor-based (opaque `next` token) for anything that can grow or change while paging; offset/limit only for small, static lists. Opinion (this document, common industry practice).
- **Versioning:** opinion: avoid breaking changes instead of versioning; when needed, a major version in the path (`/v1/`) is the most visible and easiest for customers to understand.
- **Idempotency:** `Idempotency-Key` on POSTs that create resources (see section 3) [S21].

**gRPC** suits internal service-to-service calls: Protocol Buffers contracts, generated clients in Python, Node and Go, HTTP/2 streaming [S76]. Browser clients need gRPC-Web or Connect. Pick it when there is a second service and the contract must be strict.

**GraphQL** suits clients that aggregate many resources with varied shapes (for example several front ends). It adds query cost control, caching and authorisation-per-field work [S77]. Opinion: rarely the right first choice for a PoC unless the customer already uses it.

## 10. Security basics for PoCs

- **Authentication:** do not build your own password storage. Use OIDC: a managed IdP (Auth0, Okta, Entra ID, Google, Cognito) when the customer has one, or a local **Keycloak** container for demos. Keycloak 26.8.0 was released 2026-10-01 and 26.8.1 is a security patch release [S78][S79]; a newer 26.8.x patch may exist. Use the Authorization Code flow with PKCE for browser and mobile clients (OAuth 2.0 Security Best Current Practice, RFC 9700) [S80].
- **Authorisation:** start with simple role checks in one place (middleware). Move to a policy engine (OPA, Cedar, OpenFGA) only when rules become data-driven. Opinion.
- **TLS locally:** usually unnecessary on `localhost`; when OIDC callbacks, secure cookies or service workers need HTTPS, use `mkcert` for a locally trusted certificate or a reverse proxy such as Caddy, which issues local certificates automatically [S81][S82].
- **Dependency and image scanning:** enable Dependabot or Renovate; scan images with Docker Scout, Trivy or Grype in CI. Supply-chain warning: the `aquasecurity/trivy-action` and `setup-trivy` tags were force-pushed with malicious code on 2026-03-19 (CVE-2026-33634); only immutable release v0.35.0 was unaffected [S83][S84]. Pin every third-party action to a full commit SHA [S62].
- **Least privilege:** non-root containers, read-only root filesystem where the app allows, drop Linux capabilities, no Docker socket mounts, minimal cloud IAM roles, minimal `GITHUB_TOKEN` permissions [S62].
- **Secrets:** see section 7. Run a secret scanner (for example gitleaks or GitHub secret scanning) as a pre-commit hook and in CI.

## 11. CI/CD

**Default: GitHub Actions** with one workflow on pull requests and pushes to `main`:
1. `actions/checkout`, language setup with dependency caching.
2. Lint, type-check and unit tests.
3. Integration tests with Testcontainers or `docker compose up --wait` (Docker is available on GitHub-hosted Linux runners; GitHub upgraded Docker and Compose versions on hosted runners in January 2026 [S85]).
4. `docker/setup-buildx-action` and `docker/build-push-action` (latest v7.4.0; v7 moved to the Node 24 runtime) with GitHub Actions cache (`cache-from/cache-to: type=gha`), build checks, `sbom: true` and `provenance: mode=max` [S86][S29][S30].
5. Push to GHCR, Docker Hub or the cloud registry only on `main` or tags; tag images with the commit SHA and a semantic version, never only `latest`.
6. Image scan step; optionally `actions/attest-build-provenance` or cosign signing.

Security for workflows: pin third-party actions to full commit SHAs (GitHub now also describes a workflow dependency lockfile as the stronger option where adopted), default `permissions: contents: read` and raise per job, OIDC for cloud deploys [S62]. Let Dependabot update action SHAs.

**Move on when** deploying from CI: add GitHub environments with protection rules, deploy via OIDC, and for Kubernetes consider GitOps (Argo CD or Flux) instead of `kubectl apply` from CI. Opinion.

## What could not be verified

- Exact release of Compose v5.0.0 (only "2025" from Docker docs), and Compose watch's `sync+exec` action (not on the page read).
- Valkey 9.2 details beyond the Linux Foundation press release; valkey.io changelog not read.
- RabbitMQ 4.2.0 final GA notes (features taken from AWS docs and RC notes); latest 4.3.x patch.
- Current versions of minikube, MicroK8s, k0s, Talos, k3d, Hadolint, Testcontainers libraries, cosign, Trivy, Grype, Docker Scout.
- Current pricing and free tiers of Fly.io, Railway and Render.
- The status of the IETF `Idempotency-Key` header draft.
- External Secrets Operator: the GitHub releases page did not show years; the 2026 year is inferred from ordering and context.
- Twelve-factor revision: no published revised factors found.
- Whether `docker/build-push-action` adds SBOM attestations by default (the BuildKit docs say SBOM is opt-in at the buildx level).

## Sources

Accessed 2026-12-04. Pages marked "old" are cited for durable concepts. Sources marked "(linked, not re-read)" were cited for general, long-standing descriptions of a product or concept and their content was not re-read for this document: S2, S7, S38, S43, S44, S48 to S51, S55 to S58, S69, S70, S74, S76, S77, S81, S82. All version and date claims come from sources that were read.

- [S1] Martin Fowler, "MonolithFirst" (2015, old, opinion): https://martinfowler.com/bliki/MonolithFirst.html
- [S2] Sam Newman, Building Microservices / "Monolith to Microservices" overview (opinion): https://samnewman.io/books/monolith-to-microservices/
- [S3] The Twelve-Factor App (page says last updated 2017): https://12factor.net/
- [S4] Twelve-Factor open source announcement: https://www.12factor.net/blog/open-source-announcement
- [S5] Heroku, "Heroku open sources the Twelve-Factor App definition" (Nov 2024): https://www.heroku.com/blog/heroku-open-sources-twelve-factor-app-definition/
- [S6] RFC 9111, HTTP Caching: https://www.rfc-editor.org/rfc/rfc9111.html
- [S7] MDN, HTTP caching: https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching
- [S8] AWS, Caching best practices (cache-aside, write-through, TTL): https://aws.amazon.com/caching/best-practices/
- [S9] Redis, AGPLv3 announcement: https://redis.io/blog/agplv3/
- [S10] InfoQ, Redis AGPL licence (May 2025): https://www.infoq.com/news/2025/05/redis-agpl-license
- [S11] Linux Foundation, Valkey 9.1 release: https://www.linuxfoundation.org/press/valkey-enhances-efficiency-security-and-modular-performance-with-9.1-release-and-new-ecosystem-integrations
- [S12] Linux Foundation, Valkey 9.2 release: https://www.linuxfoundation.org/press/valkey-9.2-lowers-cost-of-ai-workloads-on-existing-infrastructure-alongside-new-distributed-kv-caching-capability
- [S13] Apache Kafka 4.0.0 release announcement (2025-03-18): https://kafka.apache.org/blog/2025/03/18/apache-kafka-4.0.0-release-announcement/
- [S14] Apache Kafka 4.2.0 release announcement: https://kafka.apache.org/blog/2026/02/17/apache-kafka-4.2.0-release-announcement/
- [S15] Apache Kafka 4.3 upgrade notes: https://kafka.apache.org/43/getting-started/upgrade/
- [S16] Amazon MQ, RabbitMQ 4.2: https://docs.aws.amazon.com/amazon-mq/latest/developer-guide/rabbitmq-42.html
- [S17] RabbitMQ server releases: https://github.com/rabbitmq/rabbitmq-server/releases
- [S18] NATS release notes index and version table: https://docs.nats.io/release-notes/whats_new
- [S19] Redpanda licensing overview: https://docs.redpanda.com/current/get-started/licensing/overview
- [S20] Chris Richardson, Transactional outbox pattern: https://microservices.io/patterns/data/transactional-outbox.html
- [S21] Stripe API, Idempotent requests: https://docs.stripe.com/api/idempotent_requests
- [S22] Docker docs, Multi-stage builds: https://docs.docker.com/build/building/multi-stage/
- [S23] Docker press release, Hardened Images free and open (2025-12-17): https://www.docker.com/press-release/docker-makes-hardened-images-free-open-and-transparent-for-everyone/
- [S24] Docker blog, Free Docker Hardened Images: https://www.docker.com/blog/docker-hardened-images-for-every-developer/
- [S25] Docker docs, Docker Hardened Images: https://docs.docker.com/dhi/
- [S26] GoogleContainerTools distroless README: https://github.com/GoogleContainerTools/distroless
- [S27] Chainguard, Product release lifecycle (free tier `:latest` only, no SLA): https://edu.chainguard.dev/chainguard/chainguard-images/versions/
- [S28] Chainguard, Changes to Chainguard Images Developer Tier: https://chainguard.dev/unchained/changes-to-chainguard-images-developer-tier
- [S29] Docker docs, Build checks: https://docs.docker.com/build/checks/
- [S30] Docker docs, Build attestations: https://docs.docker.com/build/metadata/attestations/
- [S31] Docker docs, containerd image store (Engine 29 default on fresh installs): https://docs.docker.com/engine/storage/containerd/ and Docker blog, Engine v29: https://www.docker.com/blog/docker-engine-version-29/
- [S32] Broadcom, How to prepare for the Bitnami changes (2025-08-18): https://community.broadcom.com/tanzu/blogs/beltran-rueda-borrego/2025/08/18/how-to-prepare-for-the-bitnami-changes-coming-soon
- [S33] Docker blog, Broadcom's new Bitnami restrictions: https://www.docker.com/blog/broadcoms-new-bitnami-restrictions-migrate-easily-with-docker/
- [S34] Docker docs, History and development of Docker Compose: https://docs.docker.com/compose/intro/history/
- [S35] Docker Compose v5.0.0 release notes (via newreleases.io mirror of GitHub): https://newreleases.io/project/github/docker/compose/release/v5.0.0
- [S36] Docker Compose GitHub releases (v5.8.1, 2026-11-27): https://github.com/docker/compose/releases
- [S37] Docker docs, Control startup order: https://docs.docker.com/compose/how-tos/startup-order/
- [S38] Docker docs, Using profiles with Compose: https://docs.docker.com/compose/how-tos/profiles/
- [S39] Docker docs, Use Compose Watch: https://docs.docker.com/compose/how-tos/file-watch/
- [S40] Docker docs, Compose `include`: https://docs.docker.com/reference/compose-file/include/
- [S41] Docker docs, Compose `models` and provider services: https://docs.docker.com/reference/compose-file/models/ and https://docs.docker.com/compose/how-tos/provider-services/
- [S42] Docker blog, Docker acquires AtomicJar (Dec 2023): https://www.docker.com/blog/docker-whale-comes-atomicjar-maker-of-testcontainers/
- [S43] Development Containers specification: https://containers.dev/
- [S44] Google Cloud Run documentation: https://cloud.google.com/run/docs
- [S45] AWS What's New, Announcing Amazon ECS Express Mode (2025-11-21): https://aws.amazon.com/about-aws/whats-new/2025/11/announcing-amazon-ecs-express-mode
- [S46] AWS What's New, ECS Express Mode supports custom task definitions (July 2026): https://aws.amazon.com/about-aws/whats-new/2026/07/amazon-ecs-express-mode-custom-task-def/
- [S47] AWS docs, App Runner availability change: https://docs.aws.amazon.com/apprunner/latest/dg/apprunner-availability-change.html
- [S48] Azure Container Apps overview: https://learn.microsoft.com/en-us/azure/container-apps/overview
- [S49] Fly.io docs: https://fly.io/docs/
- [S50] Railway docs: https://docs.railway.com/
- [S51] Render docs: https://render.com/docs
- [S52] kind releases (v0.33.0, Kubernetes v1.37.0 default): https://github.com/kubernetes-sigs/kind/releases
- [S53] Docker docs, Docker Desktop Kubernetes: https://docs.docker.com/desktop/use-desktop/kubernetes/
- [S54] K3s blog (1.35, 1.36, 1.37 release posts): https://docs.k3s.io/blog
- [S55] minikube docs (version not checked): https://minikube.sigs.k8s.io/docs/
- [S56] MicroK8s docs (version not checked): https://microk8s.io/docs
- [S57] k0s docs (version not checked): https://docs.k0sproject.io/
- [S58] Talos Linux docs (version not checked): https://www.talos.dev/
- [S59] Kubernetes releases page: https://kubernetes.io/releases/
- [S60] Helm blog, Helm 4 released: https://helm.sh/blog/helm-4-released
- [S61] Helm blog, Helm 3 end of life: https://helm.sh/blog/helm-v3-end-of-life
- [S62] GitHub docs, Secure use reference for Actions: https://docs.github.com/en/actions/reference/security/secure-use
- [S63] The Stack, ESO finds CNCF home and volunteers (pause context): https://www.thestack.technology/crisis-wracked-eso-finds-cncf-home-lots-of-volunteers/
- [S64] External Secrets Operator releases: https://github.com/external-secrets/external-secrets/releases
- [S65] SOPS documentation: https://getsops.io/docs/
- [S66] CNCF project page, SOPS: https://www.cncf.io/projects/sops
- [S67] CNCF, OpenTelemetry graduation (2026-05-21): https://www.cncf.io/announcements/2026/05/21/cloud-native-computing-foundation-announces-opentelemetrys-graduation-solidifying-status-as-the-de-facto-observability-standard/
- [S68] OpenTelemetry specification status summary: https://opentelemetry.io/docs/specs/status/
- [S69] Grafana docs, Docker OpenTelemetry LGTM: https://grafana.com/docs/opentelemetry/docker-lgtm/
- [S70] grafana/docker-otel-lgtm repository: https://github.com/grafana/docker-otel-lgtm
- [S71] Jaeger download page (v1 EOL 2025-12-31): https://www.jaegertracing.io/download/
- [S72] CNCF, Jaeger v2 released (2024-11-12): https://www.cncf.io/blog/2024/11/12/jaeger-v2-released-opentelemetry-in-the-core/
- [S73] Kubernetes docs, Liveness, readiness and startup probes: https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/
- [S74] OpenAPI Specification: https://spec.openapis.org/oas/latest.html
- [S75] RFC 9457, Problem Details for HTTP APIs: https://www.rfc-editor.org/rfc/rfc9457.html
- [S76] gRPC introduction: https://grpc.io/docs/what-is-grpc/introduction/
- [S77] GraphQL best practices: https://graphql.org/learn/best-practices/
- [S78] Keycloak 26.8.0 released: https://www.keycloak.org/2026/10/keycloak-2680-released
- [S79] Keycloak 26.8.1 released: https://www.keycloak.org/2026/10/keycloak-2681-released
- [S80] RFC 9700, OAuth 2.0 Security Best Current Practice: https://www.rfc-editor.org/rfc/rfc9700.html
- [S81] mkcert: https://github.com/FiloSottile/mkcert
- [S82] Caddy, Automatic HTTPS (local certificates): https://caddyserver.com/docs/automatic-https
- [S83] Aqua Security, Trivy supply chain attack: https://www.aquasec.com/blog/trivy-supply-chain-attack-what-you-need-to-know/
- [S84] GitHub advisory GHSA-69fq-xp46-6x23: https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23
- [S85] GitHub changelog, Docker and Compose upgrades on hosted runners (2026-01-30): https://github.blog/changelog/2026-01-30-docker-and-docker-compose-version-upgrades-on-hosted-runners
- [S86] docker/build-push-action releases (v7.4.0): https://github.com/docker/build-push-action/releases
