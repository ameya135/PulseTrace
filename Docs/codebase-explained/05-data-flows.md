# 05 — Data Flows

This section traces how data moves through PulseTrace from the moment an agent executes in a user's application to the moment a result appears on the dashboard. Understanding these flows is essential for debugging, extending, or explaining the system.

---

## Flow 1: Span Ingestion (SDK → Dashboard)

This is the primary data flow — the "happy path" for every agent interaction.

```
User App (LangGraph node executes)
  │
  │ 1. SDK hook fires: on_agent_start / on_tool_call / on_agent_end
  │
  ▼
LangGraphTracer (pulsetrace-langgraph/hooks.py)
  │
  │ 2. Builds a Span object with:
  │    - trace_id, span_id, parent_span_id
  │    - agent_id, agent_name, agent_role
  │    - operation_type (llm_call, tool_call, handoff, etc.)
  │    - timing (start_time, end_time, duration_ms)
  │    - token counts, model name, cost
  │    - optional payloads (if PULSETRACE_CAPTURE_PAYLOADS=true)
  │
  ▼
SpanExporter → BatchExporter (pulsetrace-core/exporter.py)
  │
  │ 3. Queues the span in a background thread
  │ 4. Flushes when batch is full (size) or timer fires (100ms)
  │ 5. Converts Span → OTLP JSON (resourceSpans format)
  │ 6. HTTP POST to collector at :4318/v1/traces
  │
  ▼
Go Span Collector (collector/go/)
  │
  │ 7. HTTPReceiver.HandleHTTP parses OTLP protobuf or JSON
  │ 8. Extracts individual spans from the pdata structure
  │ 9. Routes each span to ShardedBatchers (hashed by trace_id)
  │ 10. Batcher flushes on size/time → AsyncPublisher
  │
  ▼
RedisPublisher (collector/go/internal/publisher/redis.go)
  │
  │ 11. XADD to pt:stream:spans (pipelined for throughput)
  │ 12. For lifecycle ops (handoff, state_update, etc.):
  │     also XADD to pt:stream:events
  │
  ▼
Redis Streams
  │
  ├──────────────────────────────────────────┐
  │                                          │
  ▼                                          ▼
Agent Graph Analyzer                  Evaluation Engine
(analyzer/main.py)                    (eval/main.py)
  │                                          │
  │ 13. consume_spans: XREAD loop            │ 18. consume_spans: XREAD loop
  │ 14. parse_otlp_span_to_row               │ 19. span_from_stream_dict
  │     (otlp_parse.py)                      │     (span_bridge.py)
  │ 15. GraphBuilder.process_span            │ 20. EvalPipeline.evaluate
  │     - add node/edge to in-memory graph   │     - Tier 1: schema, tokens, stall
  │     - DFS cycle check                    │     - Tier 2: drift, convergence
  │     - SHA-256 stall check                │     - Tier 3: NLI, faithfulness
  │     - FSM state transition               │     - Tier 4: LLM fallback (opt-in)
  │     - BFS cascade if error               │ 21. Write EvaluationResult to DB
  │ 16. Write span row to TimescaleDB        │ 22. XADD to pt:stream:eval_results
  │ 17. Write graph snapshot to DB + Redis   │ 23. CircuitBreakerEngine.evaluate
  │     cache at pt:graph:{session}          │
  │     Publish alerts to pt:stream:alerts   │
  │     if cycle detected                    │
  │                                          │
  └──────────────────────────────────────────┘
                     │
                     ▼
              TimescaleDB
                     │
                     ▼
           FastAPI Server (:8000)
                     │
  ┌──────────────────┼──────────────────────┐
  │                  │                      │
  ▼                  ▼                      ▼
REST API        WebSocket Bridge        WebSocket Bridge
GET /traces     WS /ws/graph/{id}       WS /ws/alerts
GET .../spans   (polls pt:graph:{id})   (XREAD pt:stream:alerts)
  │                  │                      │
  └──────────────────┼──────────────────────┘
                     │
                     ▼
            React Dashboard (:3000)
            - Agent Graph view (live updates)
            - Trace Timeline view
            - Loop Alerts view (live feed)
            - Cost Attribution view
```

### Key Design Decisions in This Flow

**Why batch at the SDK level?** To avoid sending one HTTP request per span. The `BatchExporter` accumulates spans in a queue and flushes them in batches, reducing network overhead by 10–100x for high-throughput applications.

**Why shard by trace_id at the collector?** To ensure all spans for a given trace hit the same batcher shard, maintaining per-trace ordering without global locking. FNV hashing distributes load evenly across shards.

**Why two separate consumers (analyzer + eval)?** They have different resource profiles and different concerns. The analyzer is CPU-bound (graph algorithms) and needs per-session in-memory state. The eval engine is memory-bound (ML models) and is stateless per-span. Separating them allows independent scaling.

---

## Flow 2: Loop Detection → Alert → Dashboard

A specific instance of Flow 1 that shows how a detected problem surfaces.

```
GraphBuilder.process_span detects a cycle:
  │
  │ 1. dfs.detect_cycles(edges) returns cycle_paths = [["agent-a", "agent-b", "agent-a"]]
  │ 2. graph.has_cycle = True
  │ 3. graph snapshot written to DB and Redis cache
  │
  ▼
Operational Alert Created:
  │
  │ 4. insert_operational_alert to TimescaleDB
  │    (alert_type="loop_detected", severity="warn", payload={cycle_paths})
  │ 5. XADD to pt:stream:alerts
  │    (alert_type="loop_detected", agent_id, trace_id, session_id)
  │
  ▼
Two consumers pick up the alert:
  │
  ├── Circuit Breaker Engine (eval/circuit_breaker_engine.py)
  │   │
  │   │ 6. evaluate_alert checks if any circuit_breaker_rules match
  │   │    trigger_type="loop"
  │   │ 7. If matched: _fire_rule → record event in DB,
  │   │    publish to pt:stream:alerts with action,
  │   │    dispatch webhooks (Slack, HTTP)
  │   │
  │   └── Action taken: "halt" / "pause_and_alert" / "reroute"
  │
  └── WebSocket Bridge (api/websockets/handlers.py)
      │
      │ 8. _stream_bridge reads from pt:stream:alerts via XREAD
      │ 9. Sends JSON message to all connected WS clients
      │
      ▼
  Dashboard: LoopAlerts.tsx
      │
      │ 10. WS message arrives, deduped by alert_id
      │ 11. Alert card rendered with severity, cycle path,
      │     timestamp, and "llm_free" badge
```

---

## Flow 3: Evaluation Pipeline (Tiered Escalation)

Shows how a single span moves through the evaluation tiers.

```
Span arrives in eval worker:
  │
  ▼
EvalPipeline.evaluate(span)
  │
  │ ┌─── TIER 1 (always runs) ────────────────────────────┐
  │ │                                                      │
  │ │  SchemaValidator: span.status → score                │
  │ │  TokenStatsEvaluator: z-score on token counts        │
  │ │  IsolationForestEvaluator: multivariate outlier      │
  │ │  SHA256 stall check: hash comparison                 │
  │ │                                                      │
  │ │  Result: score, confidence, verdict                  │
  │ └──────────────────────────────────────────────────────┘
  │
  │ Is result conclusive? (verdict != "unknown" AND confidence >= 0.8)
  │
  ├── YES → return result (Tier 1 only, <1ms)
  │
  ├── NO, and output text exists, and TIER_MAX >= 2:
  │   │
  │   │ ┌─── TIER 2 ──────────────────────────────────────┐
  │   │ │                                                  │
  │   │ │  DriftDetector: CUSUM on cosine distance from    │
  │   │ │    session baseline (mpnet embeddings)           │
  │   │ │  LoopConvergenceDetector: sliding window         │
  │   │ │    similarity on per-agent outputs (MiniLM)      │
  │   │ │                                                  │
  │   │ │  Result: session_degradation / loop_convergence  │
  │   │ └──────────────────────────────────────────────────┘
  │   │
  │   │ Is result conclusive?
  │   │
  │   ├── YES → return result (Tier 1+2, 5-15ms)
  │   │
  │   ├── NO, and TIER_MAX >= 3:
  │   │   │
  │   │   │ ┌─── TIER 3 ──────────────────────────────────┐
  │   │   │ │                                              │
  │   │   │ │  EntailmentEvaluator: DeBERTa NLI —          │
  │   │   │ │    "does output follow from input?"          │
  │   │   │ │  FaithfulnessEvaluator: MiniCheck —           │
  │   │   │ │    "are claims grounded in source?"          │
  │   │   │ │                                              │
  │   │   │ │  Result: faithfulness score + verdict        │
  │   │   │ └──────────────────────────────────────────────┘
  │   │   │
  │   │   │ Is result conclusive?
  │   │   │
  │   │   ├── YES → return result (Tier 1+2+3, 20-80ms)
  │   │   │
  │   │   ├── NO, and TIER_MAX >= 4 and API key set:
  │   │   │   │
  │   │   │   │ ┌─── TIER 4 ──────────────────────────────┐
  │   │   │   │ │                                          │
  │   │   │   │ │  LLMFallbackDispatcher: send to GPT-4o  │
  │   │   │   │ │    or Claude with structured prompt      │
  │   │   │   │ │  Task whitelist: rubric_scoring,         │
  │   │   │   │ │    mathematical_fact_check,              │
  │   │   │   │ │    complex_reasoning, open_ended_quality │
  │   │   │   │ │  Dedupe cache: OrderedDict + TTL         │
  │   │   │   │ │                                          │
  │   │   │   │ │  Result: structured JSON response        │
  │   │   │   │ └──────────────────────────────────────────┘
  │   │   │   │
  │   │   │   └── return result (Tier 1+2+3+4, 500ms-3s)
```

### Why This Escalation Pattern

The insight is that **most spans don't need expensive evaluation**. A span with `status="error"` is definitively bad — Tier 1 catches it in microseconds. A span whose output is 99% cosine-similar to the previous output is looping — Tier 2 catches it in milliseconds. Only genuinely ambiguous cases (e.g., "is this medical advice factually correct?") need Tier 3 or 4. The escalation pattern means the average evaluation cost approaches Tier 1 cost, not Tier 4 cost.

---

## Flow 4: MCP Cross-Boundary Trace

Shows how trace context propagates across an MCP tool call boundary.

```
User Agent (LangGraph, using pulsetrace-core)
  │
  │ 1. tracer.start_mcp_span(tool_name, params, headers)
  │    - Creates child TraceContext from current span
  │    - Injects "traceparent" header into outbound request
  │    - Injects "x-trace-context" header (PulseTrace extension)
  │    - Emits span with framework="mcp", operation_type="tool_call"
  │
  ▼
HTTP Request with headers:
  traceparent: 00-{trace_id}-{span_id}-01
  x-trace-context: {trace_id}:{span_id}:{session_id}
  │
  ▼
MCP Server (using pulsetrace-mcp-server)
  │
  │ 2. MCPServerTracer.handle_request(tool_name, params, headers)
  │    - Extracts trace context (prefers x-trace-context, falls back to traceparent)
  │    - Creates child span linked to parent via parent_span_id
  │    - Optional: CapabilityValidator checks params against JSON Schema manifest
  │    - Optional: A2AContext parses ";fw=langgraph" extension for cross-framework flag
  │
  │ 3. Tool executes within context manager
  │
  │ 4. On exit: sets end_time, duration, exports span
  │
  ▼
Both spans (client + server) share the same trace_id
  → Appear as parent-child in the trace timeline
  → Agent graph shows cross-boundary edge (dashed in dashboard)
```

---

## Flow 5: Dual-Write Migration (TimescaleDB → ClickHouse)

Shows how data flows during the storage migration phase.

```
Analyzer / Eval Engine writes a span or evaluation result:
  │
  ▼
GraphStorage.write_span_row (analyzer/storage.py)
  │
  │ 1. Primary write: INSERT into TimescaleDB spans table
  │    (ON CONFLICT DO NOTHING for idempotency)
  │
  │ 2. Check: is PULSETRACE_CLICKHOUSE_URL set?
  │
  ├── NO → done
  │
  ├── YES → DualWriter.write_spans (storage/dual_writer.py)
  │   │
  │   │ 3. Convert span row to ClickHouse format (_span_row)
  │   │ 4. ClickHouseAdapter.write_spans (storage/clickhouse_adapter.py)
  │   │    - Batch INSERT into ClickHouse MergeTree table
  │   │    - ZSTD compression on JSONB fields
  │   │ 5. On failure: log warning, continue (CH failure never blocks primary write)
  │   │
  │   └── WriteStatus: {primary_ok: true, clickhouse_ok: true/false}
```

---

## Data Retention and Lifecycle

| Data | Where Stored | Retention | Why |
|------|-------------|-----------|-----|
| Spans | TimescaleDB hypertable | 30 days (configurable) | Time-series data naturally ages out; most debugging happens within days |
| Agent graphs | TimescaleDB regular table | Soft-deleted on session expiry | Graphs are relatively small; kept for historical analysis |
| Evaluation results | TimescaleDB hypertable | 30 days (configurable) | Aligned with span retention |
| Redis streams | Redis | Auto-trimmed (MAXLEN ~) | Streams are for real-time consumption; historical data is in the DB |
| Redis graph cache | Redis key | TTL aligned with session | Cache for dashboard real-time view only |
| Circuit breaker rules | TimescaleDB regular table | Permanent | Configuration, not data |

---

**Next:** [06 — Design Patterns & Decisions](06-design-patterns.md) — the patterns used and why they were chosen.
