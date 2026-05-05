# Module: Storage Layer

**Directories:** `storage/`, `infra/db/`
**Primary Store:** TimescaleDB (PostgreSQL + TimescaleDB extension)
**Optional Analytics Store:** ClickHouse

---

## Purpose

The storage layer persists all PulseTrace data: spans, workflow traces, evaluation results, agent graphs, circuit breaker rules/events, operational alerts, AISPM policies, and billing data. It supports a migration path from TimescaleDB to ClickHouse for high-volume deployments.

---

## TimescaleDB (Primary)

### Why TimescaleDB?
Spans are time-series data: they arrive continuously, are indexed by time, and queried by time range. TimescaleDB adds automatic time-based partitioning (hypertables) to standard PostgreSQL. This means:

- **Range queries are fast**: Querying "all spans from the last 24 hours" only scans the relevant time partitions, not the entire table.
- **Automatic retention**: Old data is dropped by partition, not by row-by-row DELETE. The default 30-day retention policy is efficient even at millions of spans.
- **PostgreSQL compatibility**: All standard tools (pg_dump, pgAdmin, SQLAlchemy, asyncpg) work unchanged.

### Schema (`infra/db/migrations/001_initial.sql`)
Core tables:
- **`spans`** (hypertable, partitioned by `start_time`) — the base tracing unit.
- **`agent_events`** (hypertable) — agent lifecycle events.
- **`workflow_traces`** (hypertable) — per-trace aggregate summaries.
- **`evaluation_results`** (hypertable) — evaluation output per span.
- **`agent_graphs`** (regular table) — graph snapshots as JSONB.
- **`circuit_breaker_rules`** (regular table) — configuration.
- **`circuit_breaker_events`** (hypertable) — trigger history.

Subsequent migrations add:
- **002**: Circuit breaker refinements
- **003**: Tier 4 support columns
- **004**: Billing tables (users, workspaces, subscriptions)
- **005**: Context events for shared state debugging
- **006**: Operational alerts table
- **007**: AISPM policies table

### Indexing Strategy
Indexes are designed for the dashboard's query patterns:
- `(trace_id, start_time DESC)` — "show me all spans for this trace, newest first"
- `(session_id, start_time DESC)` — "show me all activity in this session"
- `(agent_id, start_time DESC)` — "show me this agent's history"
- `(status, start_time DESC) WHERE status != 'ok'` — partial index for error queries
- `(verdict, timestamp DESC) WHERE verdict != 'pass'` — partial index for failing evaluations

Partial indexes (WHERE clause) ensure that "show me failures" queries don't scan the majority of passing records.

---

## ClickHouse (Optional Analytics)

### Why ClickHouse?
When span volume exceeds ~50M/week, TimescaleDB's row-oriented storage becomes a bottleneck for analytical queries (aggregations across millions of spans). ClickHouse is a columnar store optimized for exactly this workload — it can scan billions of rows per second for aggregate queries.

The Langfuse/ClickHouse acquisition (January 2026) validates the choice of ClickHouse as the analytics backend for LLM observability data.

### ClickHouse Adapter (`storage/clickhouse_adapter.py`)
`ClickHouseAdapter` provides:
- **Schema management** (`ensure_schema`) — creates MergeTree tables for spans and evaluations with ZSTD compression on JSONB columns.
- **Write** (`write_spans`, `write_evaluation_results`) — batch inserts with row serialization.
- **Read** (`query_spans`, `query_evaluations`) — parameterized queries with consistent row format.

Uses `clickhouse-connect` with lazy import to avoid requiring the ClickHouse driver when not configured.

### Dual Writer (`storage/dual_writer.py`)
`DualWriter` orchestrates writes to both TimescaleDB and ClickHouse:
1. Primary write to TimescaleDB (async, via passed callable).
2. If ClickHouse is configured: secondary write (sync, via thread pool executor).
3. ClickHouse failures are logged but **never** block the primary write path.

This ensures zero-downtime migration: both stores receive the same data, and reads can be switched from TimescaleDB to ClickHouse at any time.

### Migration Utilities (`storage/migration.py`)
- `get_storage_mode()` — reads `PULSETRACE_STORAGE_MODE` (timescale | dual | clickhouse).
- `should_dual_write_clickhouse()` — returns True when mode is "dual" or ClickHouse URL is set.
- `backfill_spans_to_clickhouse()` — batch export historical spans from TimescaleDB to ClickHouse.

### API Integration (`api/ch_reads.py`)
Feature flag for ClickHouse reads: when `PULSETRACE_READ_SPANS_FROM_CLICKHOUSE=true`, the traces and evaluations routers query ClickHouse instead of TimescaleDB. Row normalization ensures the API response format is consistent regardless of backend.

---

## Redis Key Schema

Redis serves both as a message bus (Streams) and a fast cache:

| Key Pattern | Type | Purpose |
|---|---|---|
| `pt:stream:spans` | Stream | Incoming span stream (collector → analyzer/eval) |
| `pt:stream:events` | Stream | Agent lifecycle events |
| `pt:stream:eval_results` | Stream | Evaluation results (eval → API WebSocket bridge) |
| `pt:stream:alerts` | Stream | Alerts (analyzer/eval → circuit breaker, WebSocket) |
| `pt:graph:{session_id}` | String (JSON) | Current agent graph snapshot for live dashboard |
| `pt:session:{session_id}:hashes` | Sorted Set | SHA-256 state hashes for stall detection |
| `pt:session:{session_id}:stats` | Hash | CUSUM state, rolling means, standard deviation |
| `pt:trace:{trace_id}:span_ids` | List | Ordered span IDs for a trace |
| `pt:cb:state:{rule_id}:{trace_id}` | Hash | Circuit breaker per-rule evaluation state |
| `pt:kv:model_bundle_version` | String | Current model bundle semver |

---

## Where To Look

| File | Purpose |
|------|---------|
| `infra/db/migrations/001_initial.sql` | Core schema + hypertables |
| `infra/db/migrations/002-007` | Subsequent schema additions |
| `storage/clickhouse_adapter.py` | ClickHouse client |
| `storage/dual_writer.py` | Primary + secondary write orchestration |
| `storage/migration.py` | Migration utilities and backfill |
| `api/ch_reads.py` | ClickHouse read feature flag |
| `analyzer/storage.py` | Async DB access from analyzer |
