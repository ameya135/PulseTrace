# 06 — Design Patterns & Decisions

This section identifies the recurring design patterns in PulseTrace, explains why each was chosen, and notes trade-offs. When someone asks "why is it built this way?", this is the reference.

---

## 1. Protocol-Based Plugin Architecture

**Pattern:** Python `Protocol` (structural typing) for the SDK's `SpanEmitter` interface, Go `interface` for the collector's `SpanProcessor`.

**Where:** `sdks/pulsetrace-core/src/pulsetrace_core/plugin.py`, `collector/go/pkg/plugin/processor.go`

**Why:** PulseTrace must support custom framework integrations without requiring forking or modification. A Protocol-based approach means any class that implements the four methods (`on_agent_start`, `on_message`, `on_tool_call`, `on_agent_end`) is automatically compatible — no base class inheritance, no registration ceremony. This is Python's answer to Go's structural interface satisfaction.

**Trade-off:** Structural typing means the compiler can't enforce implementation at import time (unlike ABC). A broken plugin fails at runtime, not at class definition. The `@runtime_checkable` decorator partially mitigates this by enabling `isinstance` checks.

**Why not ABC?** ABCs require inheritance, which is fragile when the protocol evolves. Adding a new optional method to an ABC breaks all existing implementations. Protocols allow additive evolution — new methods can have default implementations in the concrete classes.

---

## 2. Tiered Evaluation Pipeline (Chain of Responsibility)

**Pattern:** Each evaluation tier acts as a handler in a chain. If a tier produces a conclusive result, the chain stops. If not, the next tier is consulted.

**Where:** `eval/pipeline.py` — `EvalPipeline.evaluate`

**Why:** This is the core of PulseTrace's cost-efficiency claim. By structuring evaluation as an escalation chain, cheap operations (Tier 1: <1ms, zero cost) handle the majority of spans, and expensive operations (Tier 4: 500ms–3s, per-query API cost) only run when genuinely needed.

**Trade-off:** The escalation decision uses confidence thresholds (< 0.8 → escalate). If thresholds are too aggressive, cheap tiers produce too many false "inconclusive" results and expensive tiers run unnecessarily. If too conservative, subtle quality issues slip through. The thresholds are tuned for a balance of precision and cost.

**Why not run all tiers in parallel?** Because tiers 3 and 4 have significant resource cost (model memory, API charges). Running them on every span would negate the cost advantage. The escalation pattern ensures you pay only for the tiers you actually need.

---

## 3. Producer-Consumer with Background Workers

**Pattern:** Spans are produced by SDK hooks and consumed by a background thread (SDK `BatchExporter`) or async task (eval/analyzer `XREAD` loops).

**Where:** `pulsetrace-core/exporter.py` (`BatchExporter`), `analyzer/main.py` (`consume_spans`), `eval/main.py` (`consume_spans`)

**Why:** Agent execution must never be blocked by observability. The producer-consumer pattern with a background worker thread ensures that span export is non-blocking. If the export queue is full, the oldest spans are dropped rather than blocking the agent's execution.

**Trade-off:** Spans can be lost if the background worker can't keep up (queue overflow) or if the process crashes before flushing. The `atexit` handler in `BatchExporter` mitigates the crash case, but there's an inherent tension between "never block the application" and "never lose data."

---

## 4. Sharded Batching (Collector)

**Pattern:** Incoming spans are hashed by `trace_id` and routed to one of N batcher shards. Each shard flushes independently.

**Where:** `collector/go/internal/processor/sharded.go`

**Why:** A single mutex-protected batch buffer would become a contention bottleneck under high concurrency (thousands of concurrent gRPC/HTTP connections). Sharding by `trace_id` (FNV hash) distributes load across multiple independent batchers while preserving per-trace ordering within a shard.

**Trade-off:** Sharding adds complexity and means flushes happen per-shard rather than globally. If one shard is disproportionately hot (unlikely with FNV on UUIDs), it may flush more frequently than others. The shard count defaults to `runtime.NumCPU()`, which is a reasonable heuristic.

---

## 5. Idempotent Writes (ON CONFLICT DO NOTHING)

**Pattern:** All span inserts use `ON CONFLICT DO NOTHING` to silently ignore duplicate writes.

**Where:** `analyzer/storage.py` (`write_span_row`), `api/routers/traces.py` (ingest endpoint)

**Why:** In a streaming system, at-least-once delivery is common — a Redis consumer might re-read a message after a crash, or the SDK might retry a failed export. Idempotent inserts ensure that duplicate spans don't cause errors or data corruption. The `(span_id, start_time)` composite key provides the uniqueness constraint.

**Trade-off:** True duplicates are silently dropped, which means a genuinely different span that happens to collide on `span_id` would be lost. In practice, span IDs are UUIDs, making collisions astronomically unlikely.

---

## 6. Streaming Architecture (Redis Streams as Message Bus)

**Pattern:** Components communicate via Redis Streams rather than direct function calls or REST APIs.

**Where:** Every component boundary (collector → analyzer, collector → eval, eval → dashboard via WebSocket bridge)

**Why:** Streaming decouples producers from consumers. The collector doesn't need to know that the analyzer and eval engine exist — it publishes to a stream, and any number of consumers can subscribe. This enables independent deployment, scaling, and failure isolation. If the eval engine crashes, the collector and analyzer continue operating.

**Trade-off:** Redis Streams provide at-most-once or at-least-once delivery (depending on consumer acknowledgment), not exactly-once. This is acceptable for observability data where losing an occasional span is tolerable, but would be problematic for financial transactions.

---

## 7. Context Manager Pattern (Span Lifecycle)

**Pattern:** Spans are created and closed using Python context managers (`with tracer.start_span(...) as span:`).

**Where:** `pulsetrace-core/tracer.py` (`start_span`), `pulsetrace-mcp-server/server_tracer.py` (`handle_request`)

**Why:** Context managers guarantee that spans are properly closed (end_time set, exported) even if the wrapped code raises an exception. This prevents "orphan spans" — spans that are started but never completed, which would corrupt the trace timeline.

**Trade-off:** Context managers require a `with` block, which can be awkward in deeply nested code or when span boundaries don't align with lexical scopes. The explicit `on_agent_start` / `on_agent_end` pattern in the framework SDKs provides an alternative for these cases.

---

## 8. Defense-in-Depth Authentication

**Pattern:** Multiple auth layers: middleware gate, per-route RBAC dependencies, WebSocket auth.

**Where:** `api/middleware.py` (`APIKeyMiddleware`), `api/auth.py` (`get_actor`, `get_current_user`), `api/rbac.py` (`require_at_least`), `api/websockets/handlers.py` (`_ws_authorized`)

**Why:** PulseTrace supports both API key auth (simple, for programmatic access) and JWT auth (rich, for user accounts with roles). The middleware provides a first line of defense (reject unauthorized requests early), while per-route RBAC dependencies provide granular access control (e.g., only admins can create circuit breaker rules).

**Design choice:** By default, PulseTrace starts **without** auth enabled (suitable for local development). In production, setting `PULSETRACE_API_KEY` enables the auth gate. If neither an API key nor JWT secret is configured, the server returns 503 on all routes — a fail-safe to prevent accidentally running an unprotected instance.

---

## 9. Dual-Write with Primary-First Strategy

**Pattern:** Writes go to the primary store (TimescaleDB) first, then optionally to a secondary (ClickHouse). Secondary failures are logged but never block the primary write.

**Where:** `storage/dual_writer.py`

**Why:** During the TimescaleDB → ClickHouse migration, both stores need to receive data. The primary-first strategy ensures that a ClickHouse outage doesn't cause data loss or API errors. Once the migration is complete and ClickHouse is validated, the primary can be switched.

**Trade-off:** During a ClickHouse outage, the two stores diverge. A backfill operation (`storage/migration.py`) can reconcile them after the outage resolves.

---

## 10. In-Memory Graph with Async Lock

**Pattern:** The analyzer maintains an in-memory representation of the agent graph (nodes, edges, per-session state) protected by a single `asyncio.Lock`.

**Where:** `analyzer/graph.py` (`GraphBuilder`)

**Why:** Graph algorithms (DFS, BFS) need the full graph in memory for efficient traversal. Reading from the database for every new span would add latency and complexity. The async lock serializes graph mutations while allowing concurrent database writes.

**Trade-off:** The in-memory graph is lost if the analyzer crashes. On restart, it rebuilds from database state. The single lock could become a bottleneck at extreme span rates, but for the target throughput (10K spans/s), it's sufficient.

---

## 11. Slot-Based Plugin Registry (Dashboard)

**Pattern:** The dashboard defines named extension slots (`agent.detail.sidebar`, `graph.node.overlay`, etc.) and a registry where plugins register React components into those slots.

**Where:** `dashboard/src/plugins/registry.ts`

**Why:** This allows third-party or custom UI components to extend the dashboard without modifying core code. For example, a team could add a custom "compliance status" panel to the agent detail drawer by registering a component in the `agent.detail.sidebar` slot.

**Trade-off:** Slots are predefined — plugins can only extend where slots exist. If a plugin needs a new location, a core code change is required to add the slot.

---

## 12. Fail-Silent External Calls

**Pattern:** External network calls (telemetry pings, webhook dispatches, ClickHouse writes) catch and log errors without propagating them.

**Where:** `pulsetrace-core/telemetry.py`, `eval/circuit_breaker_engine.py` (webhook dispatch), `storage/dual_writer.py`

**Why:** PulseTrace is an observability tool — it should never cause the observed system to fail. If a Slack webhook is unreachable, the circuit breaker engine logs the error and continues. If ClickHouse is down, the dual writer logs and continues with primary-only writes.

**Trade-off:** Fail-silent means failures can go unnoticed. The structured logging ensures these failures are captured for operational review, but there's no active alerting on PulseTrace's own internal failures (a common observability-of-observability challenge).

---

**Next:** [07 — Module Deep Dives](07-modules/) — detailed per-module documentation.
