# Module: Agent Graph Analyzer

**Directory:** `analyzer/`
**Language:** Python 3.11+
**Entry Point:** `analyzer/main.py`

---

## Purpose

The analyzer is the **real-time topological brain** of PulseTrace. It consumes spans and lifecycle events from Redis Streams, builds an in-memory graph of agent interactions, runs graph algorithms to detect loops, cascading failures, and session degradation, and persists results to TimescaleDB and Redis.

---

## How It Works

### Startup (`main.py`)
The analyzer starts two concurrent async tasks via `asyncio.gather`:
1. `consume_spans` — blocking `XREAD` loop on `pt:stream:spans`
2. `consume_events` — blocking `XREAD` loop on `pt:stream:events`

Both feed into a shared `GraphBuilder` instance that maintains the in-memory graph state.

### OTLP Parsing (`otlp_parse.py`)
Incoming Redis messages are in OTLP-style JSON (as published by the collector). `parse_otlp_span_to_row()` normalizes this into a database row format, handling:
- Hex-to-UUID conversion for trace/span IDs
- Nanosecond-to-datetime conversion for timestamps
- Synthetic session ID generation (UUID5 from trace_id) when session_id is missing
- Attribute extraction from nested OTLP attribute arrays
- Framework and operation_type normalization

### Graph Building (`graph.py`)
`GraphBuilder` is the central class. For each span:

1. **Add node and edge** to the in-memory per-trace graph. Nodes are agents; edges are interactions (handoffs, tool calls, messages).
2. **DFS cycle detection** — check if the new edge creates a cycle. If yes, mark the graph as cyclic and publish an operational alert.
3. **SHA-256 stall check** — compute a hash of the span's output. If the same agent produces the same hash N times, it's stalling.
4. **BFS cascade attribution** — if the span has error status, trace backward through the graph to find the root cause agent.
5. **FSM state transition** — update the session state machine (healthy → degraded → failing → etc.) based on the event type.
6. **Persist** — write the span row to TimescaleDB, update the workflow trace summary, write a graph snapshot to DB and Redis cache.

The entire mutation path is protected by a single `asyncio.Lock` to prevent concurrent modifications.

### Storage (`storage.py`)
`GraphStorage` provides async database access via SQLAlchemy:
- `write_span_row` — idempotent `ON CONFLICT DO NOTHING` insert
- `insert_workflow_trace` / `update_workflow_trace` — aggregated per-trace summaries
- `write_agent_graph_snapshot` — JSONB graph snapshots
- `insert_operational_alert` — alerts for detected anomalies
- Optional dual-write to ClickHouse when `PULSETRACE_CLICKHOUSE_URL` is set

---

## Graph Algorithms (`algorithms/`)

### DFS Cycle Detection (`dfs.py`)
Classic depth-first search with a recursion stack for directed cycle detection. Returns a list of cycle paths (e.g., `[["agent-a", "agent-b", "agent-a"]]`). Complexity: O(V+E) per invocation. Called after every new edge is added to the graph.

**Why DFS over Tarjan's or Johnson's?** DFS with a recursion stack is simpler to implement and debug. Tarjan's finds strongly connected components, which is more information than needed — we only need to know if a cycle exists and what the path is. For small-to-medium agent graphs (typically <50 nodes), the performance difference is negligible.

### BFS Cascade Attribution (`bfs.py`)
Reverse BFS from a failed agent through predecessor edges to find the root cause. Returns the cascade root and optionally the full path. Used when a span arrives with error status to answer "where did this failure originate?"

**Why BFS over DFS for cascading?** BFS finds the shortest path from root to failure, which is the most likely causal chain. DFS might find a longer, less relevant path.

### SHA-256 State Hashing (`sha256.py`)
`compute_state_hash()` — deterministic canonical hashing of agent state. Sorts JSON keys, computes SHA-256. `detect_stall()` — checks if the last N hashes are identical. Used by both the analyzer and the eval engine (shared via re-export in `eval/tier1/sha256_stall.py`).

**Why SHA-256 over simpler hashing?** SHA-256 provides a strong guarantee against collisions. For state comparison, false positives (different states mapping to the same hash) would mean missed stall detections. SHA-256 makes this astronomically unlikely.

### Session FSM (`fsm.py`)
A finite state machine tracking session health: `healthy` → `degraded` → `failing` → `ended`. Transitions are triggered by quality drops, stall detections, quality recovery, and session completion. The FSM provides a simple, auditable model of session health that feeds the dashboard's session analytics view.

---

## Key Design Decisions

**Why in-memory graph instead of database queries?** Graph algorithms (DFS, BFS) require traversing the full graph structure. Loading this from the database for every new span would add 5–50ms of latency per span. The in-memory graph provides sub-millisecond access. The trade-off: state is lost on crash (rebuilt from DB on restart).

**Why a single async lock?** At the target throughput (10K spans/s), the per-span processing time (~1ms for graph update + DFS) is fast enough that lock contention is minimal. A more complex locking scheme (per-trace locks, read-write locks) would add complexity without measurable benefit at this scale.

**Why publish alerts to both DB and Redis Streams?** The DB write is the durable record. The Redis Stream write is for real-time consumption by the WebSocket bridge and circuit breaker engine. Both paths are needed because the dashboard shows historical alerts (from DB) and live alerts (from streams).

---

## Where To Look

| File | Purpose |
|------|---------|
| `analyzer/main.py` | Entry point, Redis consumer loops |
| `analyzer/graph.py` | GraphBuilder: in-memory graph + algorithms |
| `analyzer/otlp_parse.py` | OTLP JSON → DB row conversion |
| `analyzer/storage.py` | Async DB access (TimescaleDB + optional ClickHouse) |
| `analyzer/algorithms/dfs.py` | Directed cycle detection |
| `analyzer/algorithms/bfs.py` | Cascading failure root-cause BFS |
| `analyzer/algorithms/sha256.py` | Deterministic state hashing |
| `analyzer/algorithms/fsm.py` | Session health state machine |
