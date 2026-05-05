# 03 — System Architecture

This section explains how PulseTrace's components connect, communicate, and process data. The architecture follows a **streaming pipeline pattern**: data flows from user applications through instrumentation SDKs into a collector, then fans out via a message bus to analysis and evaluation services, gets persisted to time-series storage, and is served to a real-time dashboard.

---

## High-Level Architecture Diagram

```
  ┌─────────────────────────────────────────────────────────────────┐
  │                   USER APPLICATION LAYER                         │
  │                                                                  │
  │  ┌──────────────┐  ┌───────────────┐  ┌──────────────┐         │
  │  │pulsetrace-   │  │pulsetrace-    │  │pulsetrace-   │  ...    │
  │  │core (base)   │  │langgraph      │  │autogen       │         │
  │  └──────┬───────┘  └──────┬────────┘  └──────┬───────┘         │
  └─────────┼─────────────────┼──────────────────┼─────────────────┘
            │                 │                  │
            └────────┬────────┴──────────────────┘
                     │  OTLP spans (gRPC :4317 / HTTP :4318)
                     ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  SPAN COLLECTOR (Go primary / Rust optional / Python placeholder)│
  │  - Receives OTLP spans                                           │
  │  - Validates, batches, shards by trace_id                        │
  │  - Publishes to Redis Streams                                    │
  └────────────────────────┬─────────────────────────────────────────┘
                           │  protobuf/JSON → Redis Streams
                           ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  REDIS (Streams + Key-Value Cache)                                │
  │                                                                   │
  │  pt:stream:spans          ← all incoming spans                   │
  │  pt:stream:events         ← agent lifecycle events               │
  │  pt:stream:eval_results   ← evaluation output                   │
  │  pt:stream:alerts         ← circuit breaker / loop alerts        │
  │  pt:graph:{session}       ← live agent graph JSON cache          │
  │  pt:session:{id}:hashes   ← SHA-256 state fingerprints          │
  │  pt:session:{id}:stats    ← CUSUM / rolling statistics          │
  └──────┬────────────────────────────┬──────────────────────────────┘
         │                            │
         ▼                            ▼
  ┌────────────────────┐   ┌───────────────────────────────────────┐
  │  AGENT GRAPH        │   │  EVALUATION ENGINE                     │
  │  ANALYZER           │   │                                        │
  │                     │   │  Tier 1: Deterministic (<1ms)          │
  │  - DFS cycles       │   │  Tier 2: Embeddings (5-15ms)          │
  │  - SHA-256 stalls   │   │  Tier 3: NLI + Fact-Check (20-80ms)   │
  │  - BFS cascades     │   │  Tier 4: LLM Fallback (opt-in)        │
  │  - Session FSM      │   │  + Circuit Breaker Engine              │
  └───────┬─────────────┘   └───────────┬───────────────────────────┘
          │                             │
          └──────────────┬──────────────┘
                         ▼  writes
  ┌──────────────────────────────────────────────────────────────────┐
  │  TIMESCALEDB (primary) + CLICKHOUSE (optional analytics)         │
  │                                                                   │
  │  spans (hypertable)           evaluation_results (hypertable)    │
  │  workflow_traces (hypertable)  agent_graphs                      │
  │  agent_events (hypertable)     circuit_breaker_rules/events      │
  │  operational_alerts            aispm_policies, users, workspaces │
  └────────────────────────┬─────────────────────────────────────────┘
                           │  async SQL
                           ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  FASTAPI SERVER (:8000)                                           │
  │  - REST API: /api/v1/*                                           │
  │  - WebSocket: /ws/graph, /ws/alerts, /ws/traces, /ws/evaluations │
  │  - Auth, RBAC, Audit, Billing, AISPM                             │
  └────────────────────────┬─────────────────────────────────────────┘
                           │  HTTP / WebSocket
                           ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │  REACT DASHBOARD (:3000)                                          │
  │  10 views: Agent Graph, Trace Timeline, Failure Analysis,        │
  │  Loop Alerts, Cost Attribution, Session Analytics, Memory Map,   │
  │  AISPM Risk, Latency Analytics, Tier 4 Usage                     │
  └──────────────────────────────────────────────────────────────────┘
```

---

## Component Boundaries and Responsibilities

### 1. Instrumentation SDKs (User-Side, Python)

**Boundary:** Runs inside the user's application process. The SDK's only external interaction is emitting OTLP spans over HTTP or gRPC to the collector.

**Why this boundary matters:** The SDK must be as lightweight and non-invasive as possible. It uses only **callback hooks** provided by each framework — no monkey-patching, no framework modification. If the collector is unavailable, the SDK degrades gracefully (logs a warning, continues execution). The user's application is never blocked or broken by PulseTrace.

### 2. Span Collector (Go / Rust / Python)

**Boundary:** Accepts OTLP spans from outside, publishes to Redis Streams inside the PulseTrace network.

**Why this design:** The collector is a **protocol translator and load absorber**. It speaks OTel's standard OTLP protocol on the inbound side (so any OTel-compatible SDK can send data) and writes to Redis Streams on the outbound side (PulseTrace's internal message bus). The collector also serves as a **traffic shaper** — it batches incoming spans into configurable windows (default: 100ms or 500 spans) to avoid overwhelming downstream consumers.

The three collector implementations exist because of the project's phased development: Python placeholder for rapid prototyping (Month 1), Go for production (Month 3), Rust as an optional upgrade if Go hits GC limits (Phase 3).

### 3. Redis Streams (Message Bus)

**Boundary:** Internal-only. Not exposed to user applications.

**Why Redis Streams over Kafka/RabbitMQ/NATS:** Redis Streams provide ordered, persistent messaging with consumer groups — conceptually similar to Kafka topics but with zero operational overhead. For a self-hosted single-node deployment (PulseTrace's primary deployment model), Redis is already needed for caching (graph snapshots, state hashes), so reusing it as the message bus eliminates an entire infrastructure dependency. If PulseTrace needed multi-datacenter replication or millions of partitions, Kafka would be the right choice — but that would violate the "single-command deployment" commitment.

### 4. Agent Graph Analyzer

**Boundary:** Consumes from Redis Streams, writes to TimescaleDB and Redis cache.

**Why a separate service:** The analyzer runs CPU-intensive graph algorithms (DFS cycle detection, BFS cascade attribution) that should not compete with the collector for resources. It also maintains per-session in-memory state (the graph, state hashes, FSM state) that would be lost if embedded in the stateless collector.

### 5. Evaluation Engine

**Boundary:** Consumes from Redis Streams, writes evaluation results to TimescaleDB and Redis.

**Why a separate service:** The eval engine loads ML models (sentence transformers, NLI models) that consume significant memory (up to 1.5GB for the full bundle). Isolating it into its own container/process means the collector and API server aren't burdened with model memory. It also allows independent scaling — you can run multiple eval workers if throughput demands it.

### 6. FastAPI Server

**Boundary:** Reads from TimescaleDB/ClickHouse, bridges Redis Streams to WebSocket clients.

**Why FastAPI bridges Redis to WebSocket:** The dashboard needs real-time updates (live agent graph, live alerts). Rather than having the dashboard connect directly to Redis (which would expose internal infrastructure), the API server subscribes to Redis Streams and re-publishes events over WebSocket. This keeps the internal bus internal and adds auth/filtering at the application layer.

### 7. React Dashboard

**Boundary:** Client-side SPA. Communicates only with the FastAPI server.

**Why a separate SPA vs. server-rendered:** A client-side SPA with WebSocket connections provides the real-time interactivity needed for live graph updates and alert feeds. Server-side rendering would add latency to every interaction. The SPA also enables the plugin system (slot-based component registration) without requiring server restarts.

---

## Service Communication Patterns

| Source → Destination | Protocol | Pattern |
|---|---|---|
| SDK → Collector | OTLP/HTTP or OTLP/gRPC | Request-response (fire-and-forget from SDK's perspective) |
| Collector → Redis | `XADD` (Redis Streams) | Pipelined append-only |
| Redis → Analyzer | `XREAD` (blocking) | Long-polling consumer |
| Redis → Eval Engine | `XREAD` (blocking) | Long-polling consumer |
| Analyzer → TimescaleDB | SQL `INSERT`/`UPDATE` | Async via SQLAlchemy + asyncpg |
| Eval Engine → TimescaleDB | SQL `INSERT` | Async via SQLAlchemy + asyncpg |
| API Server → TimescaleDB | SQL `SELECT` | Async via SQLAlchemy + asyncpg |
| API Server → ClickHouse | SQL `SELECT` | Sync via clickhouse-connect (thread-pooled) |
| API Server → Redis | `XREAD`, `GET` | Async long-polling (WebSocket bridge) and key reads |
| Dashboard → API Server | REST + WebSocket | HTTP/JSON + WS/JSON |

---

## Why This Architecture?

The architecture makes three deliberate trade-offs:

1. **Streaming over batch:** Spans flow through the system in near-real-time (sub-second from SDK emit to dashboard display). This is essential for the use case — if a loop is burning $50/minute in tokens, you need to know immediately, not in a nightly batch report.

2. **Separation of concerns over monolith:** The collector, analyzer, eval engine, and API server are separate processes. This adds deployment complexity but enables independent scaling and resource isolation. The eval engine's 1.5GB model bundle shouldn't cause the collector to OOM.

3. **Redis over Kafka for simplicity:** Redis Streams sacrifice Kafka's durability guarantees (multi-broker replication, exactly-once delivery) in exchange for zero operational overhead. For a self-hosted observability tool, this is the right trade-off — if Redis loses a few span messages, the dashboard shows slightly stale data for a moment. If the collector loses spans, the SDK continues operating normally.

---

**Next:** [04 — Features & Capabilities](04-features.md) — what the system does from a user perspective.
