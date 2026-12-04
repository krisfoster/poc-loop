# Datastores for PoC apps: research notes

Checked: 2026-12-04. Every version, date and licence below was checked on that date unless a row says otherwise. Source numbers like [S12] point to the Sources list at the end. Where something is an opinion, it says whose.

Scope: which datastore suits which kind of data or workload in a Sales Engineer proof of concept written in Python, Node/TypeScript or Go and run locally with Docker Compose. Caches as architecture, deployment and per-language frameworks are covered elsewhere.

How to read "Docker image": `library/<name>` means a Docker Official Image. Anything else is published by the vendor or project under its own Docker Hub namespace (or another registry). Image facts come from the Docker Hub API on the check date [S1].

## Summary table

| Workload | Default for a PoC | Credible alternatives | Avoid (for new PoCs) |
|---|---|---|---|
| Transactional / relational | PostgreSQL 18 (19.0 released 2026-11-19; pick 18 until your drivers, extensions and managed target support 19) | MySQL 8.4 / 9.7 LTS, MariaDB 11.8 or 13.x; SQLite for single-process or embedded apps | MySQL "Innovation" releases (26.x) for anything that must stay supported; SQLite when several processes or hosts write at once |
| Document data | PostgreSQL `jsonb` columns | MongoDB 9.0 when the customer runs MongoDB or Atlas; FerretDB 2.x when you need the MongoDB wire protocol on an open source licence | Building a "schemaless" app in MongoDB only to avoid writing a schema |
| Key-value, cache, ephemeral state | Valkey 9.2 | Redis 8.x Open Source (AGPLv3 option) when the customer uses Redis or needs Redis-only features | KeyDB (no release since 2023); treating a cache as the system of record |
| Full-text search | PostgreSQL built-in full-text search | Meilisearch or Typesense for typo-tolerant app search; OpenSearch 3.x or Elasticsearch 9.x for large-scale or log search; ParadeDB for BM25 inside Postgres | Running Elasticsearch or OpenSearch just to search a few thousand rows |
| Vector search (AI apps) | pgvector 0.8.x in the same Postgres | Qdrant; LanceDB or Chroma embedded for notebook-style PoCs; Weaviate, Milvus when the customer already uses them | A separate vector DB when the data and filters already live in Postgres and the corpus is small |
| Analytics / OLAP | DuckDB 2.0 (embedded) | ClickHouse for a server, high ingest or many concurrent queries; pg_duckdb to query from Postgres | Running large aggregations on the OLTP Postgres the demo also writes to |
| Time series | PostgreSQL + TimescaleDB | ClickHouse; InfluxDB 3 Core; Prometheus for metrics only | Prometheus as a general event or business-data store |
| Graph | Plain relational tables with recursive CTEs | Neo4j Community (GPLv3); Apache AGE (Cypher in Postgres) | A graph database for data that is a few joins deep |
| Event streaming / queues | Postgres table + `FOR UPDATE SKIP LOCKED` (or pgmq, River, pg-boss) for job queues | Apache Kafka 4.x (KRaft) for a real log; NATS JetStream for lightweight messaging, KV and replay | Redpanda for new work unless the customer uses it (licence changed 2026-11); kafkajs (unmaintained since 2023) |
| Object / blob storage | SeaweedFS or RustFS (Apache-2.0) as a local S3 stand-in, or the real cloud bucket | Garage (AGPL-3.0) | MinIO Community Edition (repository archived, Docker Hub images gone) |
| Multi-model | One PostgreSQL with extensions | Split out a specialised store when a measured limit is hit | Adding a new datastore per feature in a PoC |

## Decision guide

A short flow for picking a datastore for a PoC. Stop at the first "yes".

1. **Does the customer already run a datastore for this job, and is the PoC meant to prove something about it?** Use that one, at the version they run. A PoC that swaps their store for a different one proves the wrong thing.
2. **Is the app a single process (CLI, desktop, notebook, demo with one writer) with no need for network access to the data?** Use SQLite (or DuckDB if the work is analytical). No container needed.
3. **Otherwise start with one PostgreSQL 18 container.** Use the `pgvector/pgvector:pg18-*` image if there is any chance of embeddings, because it is the official Postgres image plus the extension.
   - Documents: `jsonb` columns with GIN indexes.
   - Search: `tsvector` plus GIN index.
   - Vectors: pgvector with an HNSW index.
   - Job queue: a table plus `FOR UPDATE SKIP LOCKED`, or pgmq / River / pg-boss.
   - Time series: TimescaleDB image if you need compression, retention or continuous aggregates.
   - Graph: recursive CTEs first.
4. **Add a second store only when one of these is true**, and write down which one in the PoC README:
   - You need a shared cache, rate limiting, sessions or pub/sub with sub-millisecond latency: add **Valkey**.
   - Search quality is the point of the demo (typo tolerance, facets, relevance tuning): add **Meilisearch** or **Typesense**; for log or very large corpora, **OpenSearch**.
   - The corpus is large (millions of vectors and up), needs heavy filtered vector search, multi-tenancy, or the customer evaluates a vector DB: add **Qdrant** (or the one they are evaluating).
   - Analytical queries over tens of millions of rows or more must stay fast while the app writes: add **ClickHouse**, or **DuckDB** if it can be embedded.
   - You need a durable, replayable event log with several independent consumers: add **Kafka** (KRaft, single node) or **NATS JetStream** if lighter is enough.
   - Files or blobs: add an S3-compatible store (**SeaweedFS** or **RustFS**) locally, and use the cloud's object store when deployed.
5. **Before committing, check the licence column** in the section below against how the PoC will be shared. AGPL, SSPL, BUSL and vendor licences are fine for running a local PoC, but matter if the PoC code is handed over to be embedded in a product or offered as a service.

## 1. General transactional / relational data

**Default: PostgreSQL.**

| Item | PostgreSQL | MySQL | MariaDB | SQLite | libSQL / Turso |
|---|---|---|---|---|---|
| Latest stable | 19.0 (2026-11-19); 18.7 (2026-11-12) [S2] | LTS lines 8.4.13 and 9.7.4; Innovation 26.10 (Oct 2026) [S3][S1] | 13.1.2 (2026-11-21) [S4]; `lts` tag on Docker Hub [S1] | 3.54.1 (2026-10-16) [S5] | Turso Database 0.8.4 (2026-11-20), pre-1.0; libSQL server last release 2025-02-14 [S4] |
| Licence | PostgreSQL Licence (permissive) | GPLv2 Community Edition | GPLv2 [S4] | Public domain | MIT [S4] |
| Docker image | `library/postgres` (tags 13 to 19) | `library/mysql` | `library/mariadb` | none needed (embedded) | none needed for embedded use |
| Managed later | Many: AWS RDS/Aurora, Google Cloud SQL, Azure Database for PostgreSQL, Neon, Supabase (examples, not individually checked) | RDS, Cloud SQL, Azure, HeatWave | RDS, SkySQL | n/a | Turso Cloud |

Notes:

- **PostgreSQL 19 is brand new.** It was released on 2026-11-19 and the Docker Official Image already has `19` tags [S1][S2]. Cloud providers lag the community: for example AWS listed 18.6 on 2026-08-26 and had no 18.7 listing when checked [S6]. Recommendation (Spike Loop's): pin `postgres:18` for PoCs that will move to a managed service, and revisit 19 once the managed targets support it. Pin the major version in Compose, never `latest`.
- **MySQL changed its versioning.** Oracle moved to calendar versions: 26.7 (July 2026) and 26.10 (October 2026) are Innovation releases, supported only until the next Innovation release; the existing 8.4 and 9.7 LTS lines keep their numbers, and the next LTS is planned as 28.4 [S3]. Use the `lts` or `8.4` / `9.7` tags, not `latest` or `innovation`.
- **SQLite's own guidance** on when it fits: "for device-local storage with low writer concurrency and less than a terabyte of content, SQLite is almost always a better solution"; it "will only allow one writer at any instant in time"; and "if there are many client programs sending SQL to the same database over a network, then use a client/server database engine" [S7]. For a PoC that runs as one container with one writer, SQLite is a sound choice. Do not put a SQLite file on a shared network or bind-mounted volume used by several containers.
- **libSQL vs Turso Database.** Turso's README says the Rust rewrite (Turso Database) "replaces libSQL as our intended direction", is used in production, but "we have not yet reached 1.0" and some features are experimental [S8]. Opinion (Spike Loop's): use plain SQLite unless the PoC is specifically about Turso's features (embedded replicas, sync, `BEGIN CONCURRENT`).

Client libraries (latest versions on the check date) [S9]:

| Language | PostgreSQL | MySQL / MariaDB | SQLite |
|---|---|---|---|
| Python | `psycopg` 3.3.9 (2026-11-12), `asyncpg` 0.32.0; SQLAlchemy 2.1.9 | `mysqlclient` / `PyMySQL` (not checked) | stdlib `sqlite3` |
| Node | `pg` 8.23.1, `postgres` (postgres.js) 4.2.0; Drizzle 0.45.4, Prisma (8.0 in RC) | `mysql2` 3.26.1 | `better-sqlite3` 13.2.0 |
| Go | `pgx` v5.11.0 (2026-09-07) | `go-sql-driver/mysql` v1.11.0 | `mattn/go-sqlite3` v1.14.53 (cgo), `modernc.org/sqlite` v1.64.0 and `ncruces/go-sqlite3` v0.38.2 (no cgo) |

All of the Postgres clients above are mature and actively released. Postgres has the strongest client story in all three languages.

## 2. Document data

**Default: PostgreSQL `jsonb`.** The Postgres docs say "most applications should prefer to store JSON data as `jsonb`", it supports GIN indexes for containment and jsonpath queries, and they warn that "any update acquires a row-level lock on the whole row", so keep documents to an "atomic datum" [S10]. For a PoC this gives document flexibility next to relational data in one container.

| Item | MongoDB | FerretDB |
|---|---|---|
| Latest stable | 9.0 GA late September 2026 (9.0.0 dated 2026-09-28 in the release notes); Docker tag 9.0.8 [S11][S1] | v2.7.0 (2025-11-10). No release in the 12 months to the check date, though the repo is still pushed to [S4] |
| Licence | SSPL for all versions released after 2018-10-16; not OSI open source [S12] | Apache-2.0; runs on Postgres with the DocumentDB extension (MIT, a Linux Foundation project since August 2025) [S13][S14] |
| Docker image | `library/mongo` | `ghcr.io/ferretdb/ferretdb` (the Docker Hub image says to use ghcr.io) [S1] |
| Managed | MongoDB Atlas | FerretDB Cloud; Azure DocumentDB-compatible services (not checked) |

When to pick MongoDB: the customer runs MongoDB or Atlas, or the PoC is about Atlas features (Atlas Search, Atlas Vector Search, change streams at scale). Drivers are first-party and current: `pymongo` 4.20.2, Node `mongodb` 7.10.0, Go `mongo-go-driver` v2.10.1 [S9].

When to pick FerretDB: you need MongoDB wire compatibility but cannot accept SSPL. Caveat: the release gap since November 2025 is a maturity signal worth checking again before relying on it.

Avoid: choosing a document store because the schema is "not known yet". `jsonb` handles that and keeps joins available.

## 3. Key-value and caching

**Default: Valkey.**

| Item | Valkey | Redis Open Source | KeyDB |
|---|---|---|---|
| Latest stable | 9.2.1 (2026-11-26) [S15] | 8.12.1 on GitHub (2026-12-04); Docker Official Image newest `8.12.0` [S4][S1] | v6.3.4 (2023-10-30); default branch last committed March 2024 [S4] |
| Licence | BSD-3-Clause, Linux Foundation project [S15] | Redis 8 and later: choice of RSALv2, SSPLv1 or AGPLv3. 7.4.x: RSALv2/SSPLv1 only. 7.2 and earlier: BSD-3 [S16] | BSD-3-Clause |
| Docker image | `valkey/valkey` (project image; there is no `library/valkey`) [S1] | `library/redis` | `eqalpha/keydb`, last updated 2024-07 [S1] |
| Managed | AWS ElastiCache and MemoryDB for Valkey (since Oct 2024; Valkey 9.1 on ElastiCache from 2026-06) [S17]; others not checked | Redis Cloud; Azure Managed Redis (not checked) | none checked |

Licence history in one line: Redis moved from BSD to RSALv2/SSPLv1 in March 2024 (7.4), the Linux Foundation forked 7.2 as Valkey, and Redis 8 (May 2025) added AGPLv3 as a third option. Redis 8 also folds the former Stack modules (JSON, search, time series, probabilistic) into the core distribution under the same tri-licence [S16].

When to pick Redis over Valkey: the customer uses Redis, or the PoC needs features specific to Redis 8 (for example its query engine or vector sets). AWS reports that Valkey 9.0 on ElastiCache adds full-text and hybrid search [S17], so the feature gap is narrowing; check the specific feature before choosing.

Client libraries [S9]: Python `redis` (redis-py) 8.2.0 and `valkey-glide` 2.6.0; Node `redis` 6.4.0, `ioredis` 6.1.1, `@valkey/valkey-glide` 2.6.0; Go `go-redis` v9.24.1, `valkey-go` v1.0.80. The Redis clients work against Valkey for the common command set.

**When a cache is not a database.** Opinion (Spike Loop's): if losing the Valkey container would lose data the demo needs, that data belongs in Postgres. Use Valkey for caches, sessions, rate limits, locks, leaderboards and pub/sub. If you must persist, turn on AOF and mount a volume, and say so in the README.

## 4. Search and full-text

**Default: PostgreSQL full-text search** (`tsvector`, `tsquery`, GIN index). Limits from the docs: ranking "can be expensive since it requires consulting the `tsvector` of each matching document", and the ranking functions "do not use any global information" (no corpus-wide statistics such as BM25's IDF) [S18]. It has no built-in typo tolerance (the `pg_trgm` extension helps with fuzzy matching).

| Item | Meilisearch | Typesense | OpenSearch | Elasticsearch | ParadeDB (Postgres) |
|---|---|---|---|---|---|
| Latest | v1.59.0 (2026-11-30) | v30.2 (2026-04-19) | 3.10.1 (2026-11-24) | 9.5.7 (2026-11-23); 8.19.x still patched | v0.27.1 (2026-11-24) |
| Licence | MIT for the core, BUSL-1.1 for Enterprise Edition parts [S19] | GPL-3.0 [S4] | Apache-2.0, OpenSearch Software Foundation (Linux Foundation) since Sept 2024 [S20] | Source under AGPLv3, SSPL or ELv2 (AGPL added Aug/Sept 2024); Elastic's binaries ship under the Elastic License [S21] | AGPL-3.0 community; Enterprise is commercial [S22] |
| Docker image | `getmeili/meilisearch` | `typesense/typesense` | `opensearchproject/opensearch` | `library/elasticsearch` | `paradedb/paradedb` |
| Local effort | One container, low memory | One container | One node plus Dashboards; JVM, needs memory and `vm.max_map_count` on Linux (common knowledge, not re-checked) | `start-local` script for Docker Compose, "DO NOT USE ... FOR PRODUCTION", with a one-month trial licence [S23] | Same as Postgres |
| Managed | Meilisearch Cloud | Typesense Cloud | Amazon OpenSearch Service, others | Elastic Cloud | ParadeDB Cloud |

When to pick which (opinion, Spike Loop's):

- **Meilisearch or Typesense** for search-as-you-type over product catalogues, docs or records, where typo tolerance and facets out of the box matter more than scale. Both have small footprints in Compose. Typesense had no release between April and December 2026 while its repo stayed active; check cadence before choosing it.
- **OpenSearch or Elasticsearch** for log and observability search, very large indexes, complex aggregations, or when the customer runs one of them. Prefer OpenSearch when an Apache-2.0 licence matters; prefer Elasticsearch when the customer is on Elastic.
- **ParadeDB** when you want BM25 ranking without leaving Postgres, and the AGPL is acceptable.

Clients [S9]: Python `meilisearch` 0.43.0, `typesense` 2.2.0, `opensearch-py` 3.2.0, `elasticsearch` 9.5.1; Node `meilisearch` 0.63.0, `typesense` 3.3.0, `@opensearch-project/opensearch` 3.10.0, `@elastic/elasticsearch` 9.5.1; Go `meilisearch-go` v0.37.0, `typesense-go` v3.2.0 (2025-03-27, older), `opensearch-go` v5.2.2, `go-elasticsearch` v9.5.3.

## 5. Vector search and embeddings

**Default: pgvector in the same Postgres.** pgvector 0.8.7 is the latest tag; postgresql.org announced it in early October 2026 (sources give 2026-10-02 and 2026-10-05) as a fix for an IVFFlat index build buffer overflow [S24][S25]. Licence: PostgreSQL Licence [S24]. Image: `pgvector/pgvector:pg18-trixie` (tags cover Postgres 15 to 19) [S24].

Limits to know, from the pgvector README [S24]:

- HNSW and IVFFlat indexes; `vector` indexes up to 2,000 dimensions, `halfvec` up to 4,000, `bit` up to 64,000, `sparsevec` up to 1,000 non-zero elements (HNSW only). Many current embedding models fit under these, and `halfvec` covers most of the rest.
- With approximate indexes, filtering is "applied *after* the index is scanned", which can return fewer rows than asked for. Since 0.8.0, iterative index scans (`SET hnsw.iterative_scan = strict_order`) keep scanning until enough results are found.
- Parallel HNSW builds in Docker need `--shm-size` (or `shm_size` in Compose) when `maintenance_work_mem` is raised.
- Security: 0.8.2 (Feb 2026, CVE-2026-3172) and 0.8.7 both fixed index-build buffer overflows [S25]. Pin at least 0.8.7.

Dedicated vector databases:

| Item | Qdrant | Weaviate | Milvus | Chroma | LanceDB |
|---|---|---|---|---|---|
| Latest | v1.20.3 (2026-12-01) | v1.41.1 (2026-12-04) | v3.0.7 (2026-11-30) | 1.5.9 (2026-05-05); only dev builds since [S1][S4] | v0.42.1 (2026-11-30) |
| Licence | Apache-2.0 | BSD-3-Clause, except a `wl` directory under a separate enterprise licence enabled by key [S26] | Apache-2.0 | Apache-2.0 | Apache-2.0 |
| Docker image | `qdrant/qdrant` | `semitechnologies/weaviate` | `milvusdb/milvus` | `chromadb/chroma` | none needed (embedded library) |
| Local effort | One container | One container (plus optional model containers) | Three containers in standalone Compose: etcd, MinIO and Milvus [S27] | One container, or embedded in Python | In-process |
| Managed | Qdrant Cloud | Weaviate Cloud | Zilliz Cloud | Chroma Cloud | LanceDB Cloud |

When a dedicated vector DB is worth it (opinion, Spike Loop's, consistent with the pgvector limits above):

- The customer is evaluating that product, or already runs it.
- Vector count or query rate is large enough that HNSW memory and build time start to hurt the OLTP database (as a rough guide, tens of millions of vectors, but measure).
- Heavy filtered search, multi-tenancy, quantisation options or hybrid search are the point of the demo.
- Otherwise, keeping vectors next to the rows they describe in Postgres avoids sync code and a second store.

Choosing between them: Qdrant is the simplest single-container server with first-party clients in all three languages. LanceDB and Chroma suit notebook or single-process Python PoCs. Milvus is heavy locally and its default Compose file uses MinIO as object storage; with MinIO Community images no longer published upstream (section 10), check which image the Compose file pins. Chroma's slower stable cadence since May 2026 is worth noting.

Clients [S9]: Python `qdrant-client` 1.20.0, `weaviate-client` 4.25.1, `pymilvus` 3.0.4, `chromadb` 1.5.9, `lancedb` 0.42.1; Node `@qdrant/js-client-rest` 1.20.0, `weaviate-client` 3.15.3, `@zilliz/milvus2-sdk-node` 3.0.11, `chromadb` 3.5.0, `@lancedb/lancedb` 0.42.1; Go `qdrant/go-client` v1.20.3, `weaviate-go-client` v6.0.1, Milvus Go client in the main repo's `client` module (the old `milvus-sdk-go` repo is archived and marked deprecated) [S4]. Python `psycopg` and Node `pg` work with pgvector directly; `pgvector-python` and `pgvector-node` helper packages exist (not version-checked).

## 6. Analytics / OLAP

**Default: DuckDB, embedded.** DuckDB 2.0.0 LTS was announced 2026-10-21 and 2.0.1 LTS on 2026-11-20; the 1.4 line was the previous LTS [S28]. Licence MIT [S4]. In-process in Python (`duckdb` 2.0.1), Node (`@duckdb/node-api` 2.0.1) and Go (`duckdb/duckdb-go` v2.20001.0; the older `marcboeker/go-duckdb` has moved to the DuckDB org) [S9]. There is an official CLI image, `duckdb/duckdb`, but most PoCs do not need a container. It reads Parquet, CSV and JSON directly, and can attach to Postgres.

**Server option: ClickHouse.** Apache-2.0. Docker Official Image `library/clickhouse` (newest tag 26.11.3.10) and the vendor image `clickhouse/clickhouse-server`; GitHub marks v26.9.46.12-stable (2026-12-04) as its latest release [S1][S4]. Pick it when the PoC needs a shared server, high ingest rates, many concurrent analytical queries, or the customer uses ClickHouse Cloud. Clients: Python `clickhouse-connect` 1.14.0, Node `@clickhouse/client` 1.25.0, Go `clickhouse-go` v2.52.0 [S9].

**"Postgres for analytics" options:**

- `pg_duckdb` v1.2.2 (2026-11-23, MIT): runs DuckDB's engine inside Postgres for analytical queries and Parquet access [S4].
- TimescaleDB's columnstore (Hypercore) and continuous aggregates, under the Tiger Data Licence (section 7) [S29].
- ParadeDB adds aggregations and facets on its search index (AGPL) [S22].

Avoid: big aggregations on the same Postgres instance that the demo's write path depends on, if the data is large enough to make them slow. Either move them to DuckDB / ClickHouse or use one of the extensions above.

## 7. Time series

**Default: PostgreSQL with TimescaleDB.** Latest 2.32.2 (2026-12-01) [S4]. Licence split: the Apache 2 Edition is Apache-2.0; the Community Edition (the default) is under the Tiger Data Licence (TSL) and adds columnstore, continuous aggregates, retention policies, jobs and gap-filling. TSL is free to self-host, modify and run in production, but you "cannot sell it as a service" [S29]. Image: `timescale/timescaledb` [S1]. Managed: Tiger Cloud (Timescale renamed to Tiger Data). Clients: any Postgres driver.

| Item | InfluxDB 3 Core | ClickHouse | Prometheus |
|---|---|---|---|
| Latest | 3.12.3 (2026-11-23) [S4] | see section 6 | v3.16.0 (2026-11-05) [S4] |
| Licence | MIT or Apache-2.0 at the user's choice [S30] | Apache-2.0 | Apache-2.0 |
| Docker image | `library/influxdb` with `3-core` / `3.12-core` tags (`latest` still points to the 2.x line, so pin the tag) [S1] | `library/clickhouse` | `prom/prometheus` |
| Limits | Historical query capability, HA and read replicas are Enterprise-only [S31] | general OLAP engine | local storage "is not clustered or replicated" and not durable against drive or node outages; long-term storage goes through remote write [S32] |
| Managed | InfluxDB Cloud | ClickHouse Cloud | Amazon Managed Service for Prometheus, Grafana Cloud (not checked) |

When to pick: InfluxDB 3 when the customer uses Influx or the demo is about line-protocol ingest; ClickHouse when time series is one part of a wider analytics PoC; Prometheus only for operational metrics scraped from the PoC itself, never as the application's data store. Clients: Python `influxdb3-python` 0.21.0 [S9].

## 8. Graph

**Default: no graph database.** Opinion (Spike Loop's): most PoC "graphs" are a few levels of relationships, which relational tables and `WITH RECURSIVE` queries handle fine. Reach for a graph store when the demo is about multi-hop traversal, path finding or graph algorithms, or the customer uses one.

| Item | Neo4j | Apache AGE |
|---|---|---|
| Latest | 2026.10.2 (calendar versioning); 5.26.x line still patched (5.26.34) [S1][S4] | Released per Postgres major: `PG18/v1.8.0-rc0` (2026-07-09) and `PG17/v1.7.0-rc0` (2026-02-11). AGE names releases "rc0"; GitHub does not mark them pre-release. No PG19 build seen [S4] |
| Licence | Community Edition GPLv3; Enterprise under the Neo4j Software Agreement [S33] | Apache-2.0 |
| Docker image | `library/neo4j` (`community` and `enterprise` tags) | `apache/age` |
| Query language | Cypher | openCypher inside SQL |
| Managed | Neo4j AuraDB | none from the project; depends on the managed Postgres allowing the extension (Azure offers it, not re-checked) |
| Clients | Python `neo4j` 6.4.1, Node `neo4j-driver` 6.3.2, Go `neo4j-go-driver` v6.4.0 [S9] | any Postgres driver |

Pick Neo4j for a graph-centric demo with the best tooling and drivers. Pick AGE when you want Cypher next to relational data in one Postgres, and accept a smaller ecosystem and slower release cadence.

## 9. Event streaming, messaging and queues used as storage

**Default for background jobs: Postgres as a queue.** The Postgres docs say `SKIP LOCKED` "can be used to avoid lock contention with multiple consumers accessing a queue-like table" while warning it is "not suitable for general purpose work" [S34]. Libraries that package the pattern:

- `pgmq` v1.13.2 (2026-11-18, PostgreSQL licence): SQS-style queue as an extension [S4].
- River v0.51.2 (2026-11-09, MPL-2.0): Go job queue on Postgres [S4].
- `pg-boss` 12.41.0 (2026-12-04, MIT): Node job queue on Postgres [S4][S9].

The job and the business write can share one transaction, which removes a class of dual-write bugs. Opinion (Stephan Schmidt, AmazingCTO): Postgres can replace Kafka, RabbitMQ, MongoDB and Redis "up to millions of users" [S35]. Counter-view (Redgate Simple Talk): treating Postgres as the answer to everything leads to piling on extensions [S36]. Spike Loop's position: for a PoC, start with Postgres and add a broker when the demo needs a replayable log or fan-out to many independent consumers.

| Item | Apache Kafka | NATS (JetStream) | Redpanda |
|---|---|---|---|
| Latest | 4.4.0 (2026-10-22) [S37] | v2.15.3 (2026-11-11) [S4] | v26.2.2 (2026-08-22) last GitHub release [S4] |
| Licence | Apache-2.0 | Apache-2.0 | Redpanda Community Edition License, last updated 2026-11-05: proprietary, free for internal use up to 50 cores, no modification, no offering as a streaming service [S38]. GitHub repo archived (read-only) [S39] |
| Notes | KRaft only since 4.0 (2025-03-18), no ZooKeeper; a single-node broker in Compose is now one container [S40] | Persistence with at-least-once delivery, replay, plus built-in key-value and object stores [S41] | Kafka API compatible, single binary |
| Docker image | `apache/kafka` | `library/nats` (enable JetStream with `-js`) | `redpandadata/redpanda` (still published) |
| Managed | Confluent Cloud, Amazon MSK, others | Synadia Cloud | Redpanda Cloud |

Clients [S9]:

- Kafka: Python `confluent-kafka` 2.16.2; Node `@confluentinc/kafka-javascript` 1.11.1 (avoid `kafkajs`, last published 2023-02-27); Go `franz-go` v1.22.4 or `confluent-kafka-go` v2.16.1 (cgo).
- NATS: Python `nats-py` 2.17.0; Node `@nats-io/jetstream` 3.5.0 with the `@nats-io/*` packages (the older `nats` package was last published 2025-03-19); Go `nats.go` v1.56.0.

When to pick: Kafka when the customer uses Kafka or the demo needs a partitioned, replayable log and Kafka Connect or stream processing. NATS when you need lightweight pub/sub, request/reply and durable streams with a small footprint. Redpanda only when the customer uses it; its November 2026 licence change and archived public repo make it a poor default.

## 10. Object and blob storage locally

**MinIO Community Edition is no longer a safe default.** Upstream stopped publishing Community Docker images and binaries in October 2025, declared maintenance mode in December 2025, and archived the repository in February 2026 [S42]. The repo README now reads "THIS REPOSITORY IS NO LONGER MAINTAINED" and points to "AIStor Free" and "AIStor Enterprise" [S43]. `minio/minio` no longer resolves on Docker Hub [S1]. Old code is AGPL-3.0. Docker offers paid Extended Lifecycle Support for MinIO images for teams that must stay on it [S44].

Alternatives with current releases and images:

| Item | SeaweedFS | RustFS | Garage |
|---|---|---|---|
| Latest | 4.56 (2026-11-30) [S4] | 1.0.7 (2026-11-26) [S4] | v2.6.0 (2026-11-24); v3.0.0-beta1 out [S45] |
| Licence | Apache-2.0 | Apache-2.0 | AGPL-3.0 |
| Docker image | `chrislusf/seaweedfs` | `rustfs/rustfs` | `dxflrs/garage` |
| Notes | Mature, S3 gateway plus filer | Positioned as a MinIO replacement; MinIO on-disk compatibility is opt-in and MinIO-encrypted objects are not readable [S46] | Built for small self-hosted geo-distributed clusters; needs a short layout setup step |

Opinion (Spike Loop's): for a PoC, the S3 API is the contract. Use the AWS SDKs (Python `boto3` 1.44.18, Node `@aws-sdk/client-s3` 3.1185.0, Go `aws-sdk-go-v2`) with a configurable endpoint, run SeaweedFS or RustFS locally, and point at the real bucket (S3, GCS via interoperability, Azure through a gateway, Cloudflare R2) when deployed. Avoid the `minio` SDK packages for new code (Python `minio` last released 2025-11-27) [S9]. Small files can live in Postgres `bytea`; anything over a few MB belongs in object storage.

## 11. Multi-model and "just use Postgres"

The case for one Postgres in a PoC: one container, one backup, one connection string, transactions across documents, vectors, queue jobs and relational rows, and mature drivers in all three languages. The extensions above (pgvector, TimescaleDB, AGE, pg_duckdb, pgmq, ParadeDB, DocumentDB) cover most workloads at PoC scale. Opinion pieces: [S35] for, [S36] against.

Limits to state honestly (Spike Loop's summary of the sections above):

- Extensions bring their own licences (TSL, AGPL) and are not all available on every managed Postgres. Check the target service before relying on one.
- Search relevance in built-in FTS lacks corpus statistics and typo tolerance [S18].
- pgvector has dimension limits and post-filtering behaviour to manage [S24].
- Analytical scans, vector index builds and queue churn compete with OLTP for the same CPU, memory and vacuum budget. ClickHouse's own (vendor) write-up lists IOPS, vacuum and WAL throughput as the pressure points [S47].
- Postgres is not a cache: no TTLs, and connection setup costs more than a Valkey round trip.

The PoC-friendly rule: start with one Postgres; add a specialised store when a demo requirement or a measured limit calls for it, and write the reason in the README.

## Could not verify

- Exact pgvector 0.8.7 release date (EDB says 2026-10-02, the postgresql.org mail is dated 2026-10-05) and whether the CVE in that announcement is registered.
- Docker Hub "Verified Publisher" or "Sponsored OSS" status for non-library images; only namespace and last update were checked.
- Managed-service availability and versions, except AWS RDS for Postgres and ElastiCache for Valkey.
- Which MinIO image Milvus's current Compose file pins.
- Python MySQL driver versions, pgvector helper package versions, Typesense and Neo4j feature limits for Community vs Enterprise.
- Apache AGE support on any specific managed Postgres.
- Whether the Redpanda Community Edition source is still published anywhere after the GitHub repo was archived.

## Sources

All checked 2026-12-04.

- [S1] Docker Hub API, repository and tag metadata for each image named above: https://hub.docker.com/v2/repositories/library/postgres/ (same pattern per image; for example https://hub.docker.com/v2/repositories/valkey/valkey/tags)
- [S2] PostgreSQL home page, release list (19.0 on 2026-11-19, 18.7 on 2026-11-12): https://www.postgresql.org/
- [S3] Oracle MySQL blog, calendar versioning, LTS and Innovation: https://blogs.oracle.com/mysql/a-more-predictable-mysql-release-model-calendar-versions-lts-and-innovation and October 2026 releases: https://blogs.oracle.com/mysql/mysql-october-2026-ga-releases-now-available
- [S4] GitHub releases, tags, licence and archive status via the GitHub API for each repository named above, for example https://github.com/valkey-io/valkey/releases, https://github.com/duckdb/duckdb/releases, https://github.com/apache/age/releases, https://github.com/Snapchat/KeyDB, https://github.com/FerretDB/FerretDB/releases
- [S5] SQLite release history: https://sqlite.org/changes.html
- [S6] AWS What's New, RDS for PostgreSQL minor versions (2026): https://aws.amazon.com/about-aws/whats-new/2026/05/amazon-rds-postgresql/
- [S7] SQLite, Appropriate Uses For SQLite: https://www.sqlite.org/whentouse.html
- [S8] Turso Database README and FAQ: https://github.com/tursodatabase/turso
- [S9] Package registries: https://pypi.org/ (JSON API per package), https://registry.npmjs.org/ (per package), and GitHub releases for Go modules (for example https://github.com/jackc/pgx/releases)
- [S10] PostgreSQL docs, JSON types: https://www.postgresql.org/docs/current/datatype-json.html
- [S11] MongoDB 9.0 release notes: https://www.mongodb.com/docs/manual/release-notes/9.0/
- [S12] MongoDB licensing, Community Edition: https://www.mongodb.com/legal/licensing/community-edition
- [S13] FerretDB README: https://github.com/FerretDB/FerretDB
- [S14] Linux Foundation, DocumentDB announcement (Aug 2025): https://www.linuxfoundation.org/press/linux-foundation-welcomes-documentdb-to-advance-open-developer-first-nosql-innovation
- [S15] Valkey home page: https://valkey.io/
- [S16] Redis licences page: https://redis.io/legal/licenses/
- [S17] AWS What's New, ElastiCache for Valkey (2024-10) https://aws.amazon.com/about-aws/whats-new/2024/10/amazon-elasticache-valkey and Valkey 9.0 (2026-05) https://aws.amazon.com/about-aws/whats-new/2026/05/valkey-amazon-elasticache/
- [S18] PostgreSQL docs, controlling text search: https://www.postgresql.org/docs/current/textsearch-controls.html
- [S19] Meilisearch LICENSE: https://github.com/meilisearch/meilisearch/blob/main/LICENSE
- [S20] OpenSearch 3.0 announcement: https://opensearch.org/blog/unveiling-opensearch-3-0/
- [S21] Elastic licensing FAQ: https://www.elastic.co/pricing/faq/licensing
- [S22] ParadeDB README: https://github.com/paradedb/paradedb
- [S23] Elastic local development quickstart: https://www.elastic.co/docs/deploy-manage/deploy/self-managed/local-development-installation-quickstart
- [S24] pgvector README: https://github.com/pgvector/pgvector
- [S25] postgresql.org news, pgvector 0.8.2 security release: https://www.postgresql.org/about/news/pgvector-082-released-3245 and EDB pgvector release notes: https://www.enterprisedb.com/docs/pg_extensions/pgvector/rel_notes/
- [S26] Weaviate LICENSE: https://github.com/weaviate/weaviate/blob/main/LICENSE
- [S27] Milvus standalone with Docker Compose: https://milvus.io/docs/install_standalone-docker-compose.md
- [S28] DuckDB news: https://duckdb.org/news/
- [S29] Tiger Data, TimescaleDB editions: https://www.tigerdata.com/docs/about/latest/timescaledb-editions
- [S30] InfluxDB README, licence section: https://github.com/influxdata/influxdb
- [S31] InfluxDB 3 Core docs: https://docs.influxdata.com/influxdb3/core/
- [S32] Prometheus storage docs: https://prometheus.io/docs/prometheus/latest/storage/
- [S33] Neo4j licensing: https://neo4j.com/licensing/
- [S34] PostgreSQL docs, SELECT locking clause: https://www.postgresql.org/docs/current/sql-select.html
- [S35] Stephan Schmidt, AmazingCTO, Postgres for everything (opinion; page says updated Dec 2025): https://www.amazingcto.com/postgres-for-everything/
- [S36] Redgate Simple Talk, "Why PostgreSQL shouldn't be your app's answer to everything" (opinion): https://www.red-gate.com/simple-talk/featured/why-postgresql-shouldnt-be-your-apps-answer-to-everything/
- [S37] Apache Kafka downloads: https://kafka.apache.org/community/downloads/
- [S38] Redpanda Community Edition License: https://www.redpanda.com/legal/redpanda-community-edition-license
- [S39] Redpanda repository README (archived): https://github.com/redpanda-data/redpanda
- [S40] Apache Kafka 4.0.0 release announcement (2025-03-18): https://kafka.apache.org/blog/2025/03/18/apache-kafka-4.0.0-release-announcement/
- [S41] NATS docs, JetStream: https://docs.nats.io/nats-concepts/jetstream
- [S42] Linuxiac, MinIO ends active development (secondary source): https://linuxiac.com/minio-ends-active-development/
- [S43] MinIO repository README: https://github.com/minio/minio
- [S44] Docker blog, MinIO end of life and Docker ELS: https://www.docker.com/blog/minio-end-of-life-how-to-stay-patched-and-audit-ready-with-docker-els/
- [S45] Garage releases: https://git.deuxfleurs.fr/Deuxfleurs/garage/releases
- [S46] RustFS README: https://github.com/rustfs/rustfs
- [S47] ClickHouse, managed Postgres for AI and real-time apps (vendor write-up): https://clickhouse.com/fr/resources/engineering/managed-postgres-for-ai-and-real-time-apps
