# Architecture guide: datastores

Checked: 2026-12-04
Evidence: https://github.com/krisfoster/poc-loop/blob/main/docs/architecture/research/databases.md

Which datastore a PoC should use, for any language. The language guides name the client libraries.

How to use it:

- If the customer already runs a datastore for this job and the PoC is meant to prove something about it, use theirs, at the version they run.
- Otherwise follow the steps below and stop at the first that fits.
- Licences matter when the PoC is handed over. AGPL, SSPL, BUSL and vendor licences are fine for running a local PoC, but check them if the code may be embedded in a product or offered as a service.
- Versions and licences change. If `Checked:` is more than 6 months old, or a choice depends on a version, a licence or whether a project is maintained, check it with `/spike-loop:poc-research` first.

## Steps

1. **One process, one writer, no network access to the data** (a CLI, a notebook, a single-user demo): SQLite, or DuckDB for analytical work. No container.
2. **Otherwise, one PostgreSQL 18 container.** Use the `pgvector/pgvector:pg18` image if embeddings are possible. Pin the major version, never `latest`. Cover the other workloads inside it before adding a store:
   - documents: `jsonb` columns with GIN indexes;
   - full-text search: `tsvector` with a GIN index (`pg_trgm` for fuzzy matching);
   - vectors: pgvector with an HNSW index (0.8.7 or later);
   - job queue: a table with `FOR UPDATE SKIP LOCKED`, or a library built on it;
   - time series: TimescaleDB when compression, retention or continuous aggregates are needed;
   - graph: recursive CTEs.
3. **Add a second store only for a reason from the table below**, and write the reason in the README.

## Choices

| Workload | Default | Alternatives (when) | Avoid |
|---|---|---|---|
| Relational | PostgreSQL 18 | MySQL 8.4 or 9.7 LTS, or MariaDB (the customer runs it); SQLite (one process, one writer) | MySQL Innovation releases (26.x); SQLite with several writers or hosts; PostgreSQL 19 until the managed targets support it |
| Documents | Postgres `jsonb` | MongoDB (the customer runs MongoDB or Atlas; SSPL licence); FerretDB (MongoDB protocol on an open source licence; check its release activity) | MongoDB only to avoid writing a schema |
| Cache, sessions, rate limits, pub/sub | Valkey (BSD-3) | Redis 8 (the customer uses Redis or needs a Redis-only feature; RSALv2, SSPL or AGPLv3) | KeyDB (no release since 2023); a cache as the only copy of data the demo needs |
| Full-text search | Postgres full-text search | Meilisearch or Typesense (search quality is the point: typo tolerance, facets); OpenSearch (logs or very large data, Apache-2.0); Elasticsearch (the customer runs Elastic); ParadeDB (BM25 inside Postgres, AGPL) | Elasticsearch or OpenSearch to search a few thousand rows |
| Vectors | pgvector in the same Postgres | Qdrant (tens of millions of vectors, heavy filtered or hybrid search, or the customer evaluates a vector database); LanceDB or Chroma (embedded, single-process Python); Weaviate or Milvus (the customer runs them) | A separate vector database for a small corpus already in Postgres |
| Analytics | DuckDB (embedded) | ClickHouse (a server, high ingest, many concurrent queries); pg_duckdb (query from Postgres) | Heavy aggregations on the database the app writes to |
| Time series | Postgres with TimescaleDB | ClickHouse; InfluxDB 3 Core; Prometheus for metrics only | Prometheus as an application data store |
| Graph | Tables with recursive CTEs | Neo4j Community (GPLv3); Apache AGE (Cypher in Postgres) | A graph database for data a few joins deep |
| Event log or broker | Postgres job queue (`SKIP LOCKED`) | Kafka 4 in KRaft mode (a durable, replayable log with several consumers); NATS JetStream (lighter messaging and replay) | Redpanda for new work (proprietary licence since 2026-11, repository archived); kafkajs (unmaintained) |
| Files and blobs | The cloud's object store when deployed; SeaweedFS or RustFS (Apache-2.0) as a local S3 stand-in | Garage (AGPL) | MinIO Community Edition (archived, images no longer published) |
| Several of the above | One Postgres with extensions | Split out a store when a measured limit is hit | A new datastore per feature |

## Notes

- pgvector filters after the index scan, so a filtered query can return fewer rows than asked for. Turn on iterative scans (`SET hnsw.iterative_scan = strict_order`).
- Valkey speaks the Redis protocol: the Redis clients work against it for the common commands.
- If losing the Valkey container would lose data the demo needs, that data belongs in Postgres.
- Run migrations as committed files, not ORM auto-migrate.
