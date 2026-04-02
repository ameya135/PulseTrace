# PulseTrace API Reference

Base URL: `http://localhost:8000`

Interactive Swagger UI: http://localhost:8000/api/docs

Machine-readable OpenAPI 3.1 spec: [api-reference.json](api-reference.json)

---

## Authentication

If `PULSETRACE_API_KEY` is set, all REST requests must include the header:

```
X-API-Key: <your-api-key>
```

WebSocket connections are not authenticated in Phase 1.

---

## Health

### `GET /api/v1/health`

Liveness probe — returns immediately without DB/Redis access.

**Response 200**
```json
{ "status": "ok" }
```

---

### `GET /api/v1/status`

Returns runtime configuration details.

**Response 200**
```json
{
  "status": "ok",
  "eval_tier_max": 2,
  "model_bundle_version": "0.1.0"
}
```

---

## Traces

### `GET /api/v1/traces`

List workflow traces with optional filtering.

**Query Parameters**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | integer | `50` | Max results (1–200) |
| `offset` | integer | `0` | Pagination offset |
| `session_id` | UUID | — | Filter by session |
| `status` | string | — | Filter by status (`ok`, `error`) |

**Response 200**
```json
{
  "items": [
    {
      "trace_id": "...",
      "session_id": "...",
      "start_time": "2026-04-01T12:00:00Z",
      "status": "ok",
      "total_cost_usd": 0.0042,
      "total_input_tokens": 1200,
      "total_output_tokens": 400
    }
  ],
  "total": 100,
  "limit": 50,
  "offset": 0
}
```

---

### `GET /api/v1/traces/{trace_id}`

Get a single workflow trace by ID.

**Path Parameters**

| Parameter | Type | Description |
|-----------|------|-------------|
| `trace_id` | UUID | Trace identifier |

**Response 200** — trace object

**Response 404**
```json
{ "detail": "Trace not found" }
```

---

### `GET /api/v1/traces/{trace_id}/spans`

Get all spans for a trace, ordered by start time.

**Response 200** — array of span objects
```json
[
  {
    "span_id": "...",
    "trace_id": "...",
    "agent_id": "researcher-01",
    "agent_name": "Researcher",
    "framework": "langgraph",
    "operation_type": "llm_call",
    "start_time": "2026-04-01T12:00:00.123Z",
    "end_time": "2026-04-01T12:00:01.456Z",
    "duration_ms": 1333.0,
    "input_tokens": 512,
    "output_tokens": 128,
    "cost_usd": 0.0024,
    "status": "ok"
  }
]
```

---

### `GET /api/v1/traces/{trace_id}/graph`

Get the agent graph topology for a trace (produced by the Agent Graph Analyzer).

**Response 200**
```json
{
  "trace_id": "...",
  "nodes": [{"id": "researcher-01", "label": "Researcher", "framework": "langgraph"}],
  "edges": [{"source": "researcher-01", "target": "writer-01", "operation": "handoff"}],
  "anomalies": [],
  "last_updated": "2026-04-01T12:00:02Z"
}
```

**Response 404** — graph not yet computed for this trace

---

### `GET /api/v1/traces/{trace_id}/evaluations`

Get all evaluation results for a trace, ordered by timestamp descending.

**Response 200** — array of evaluation result objects

---

### `POST /api/v1/ingest/spans`

Ingest spans directly via REST (alternative to OTLP collector). Returns 202 Accepted.

**Request Body**
```json
{
  "spans": [
    {
      "span_id": "...",
      "trace_id": "...",
      "session_id": "...",
      "agent_id": "researcher-01",
      "agent_name": "Researcher",
      "framework": "langgraph",
      "operation_type": "llm_call",
      "start_time": "2026-04-01T12:00:00.123Z",
      "status": "ok",
      "otel_attributes": {}
    }
  ]
}
```

**Response 202**
```json
{ "accepted": 1 }
```

---

## Sessions

### `GET /api/v1/sessions`

List all sessions (grouped by `session_id` across traces).

**Query Parameters**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | integer | `50` | Max results (1–200) |
| `offset` | integer | `0` | Pagination offset |

**Response 200**
```json
{
  "items": [
    {
      "session_id": "...",
      "first_seen": "2026-04-01T10:00:00Z",
      "last_seen": "2026-04-01T12:30:00Z",
      "trace_count": 5,
      "total_cost_usd": 0.0210
    }
  ],
  "total": 12,
  "limit": 50,
  "offset": 0
}
```

---

### `GET /api/v1/sessions/{session_id}`

Get aggregate metrics for a session.

**Response 200**
```json
{
  "session_id": "...",
  "first_seen": "2026-04-01T10:00:00Z",
  "last_seen": "2026-04-01T12:30:00Z",
  "trace_count": 5,
  "total_cost_usd": 0.0210,
  "total_input_tokens": 15000,
  "total_output_tokens": 4200
}
```

**Response 404** — session not found

---

### `GET /api/v1/sessions/{session_id}/traces`

List all traces for a session.

**Query Parameters**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | integer | `50` | Max results (1–200) |
| `offset` | integer | `0` | Pagination offset |

**Response 200** — paginated list of trace objects

---

## Agents

### `GET /api/v1/agents`

List all observed agents with aggregated stats.

**Query Parameters**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | integer | `50` | Max results (1–200) |
| `offset` | integer | `0` | Pagination offset |

**Response 200**
```json
{
  "items": [
    {
      "agent_id": "researcher-01",
      "agent_name": "Researcher",
      "framework": "langgraph",
      "span_count": 42,
      "total_cost_usd": 0.084,
      "last_seen": "2026-04-01T12:00:00Z"
    }
  ],
  "total": 8,
  "limit": 50,
  "offset": 0
}
```

---

### `GET /api/v1/agents/{agent_id}/history`

Get the span history for a specific agent, ordered by time descending.

**Query Parameters**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | integer | `100` | Max results (1–500) |

**Response 200** — array of span summaries
```json
[
  {
    "span_id": "...",
    "trace_id": "...",
    "session_id": "...",
    "start_time": "2026-04-01T12:00:00Z",
    "end_time": "2026-04-01T12:00:01.4Z",
    "duration_ms": 1400.0,
    "input_tokens": 512,
    "output_tokens": 128,
    "cost_usd": 0.0024,
    "status": "ok"
  }
]
```

---

## Evaluations

### `GET /api/v1/evaluations/summary`

Aggregate statistics for all evaluation results.

**Response 200**
```json
{
  "total_evaluations": 500,
  "llm_free_count": 420,
  "pass_count": 460,
  "warn_count": 30,
  "fail_count": 10,
  "avg_latency_ms": 12.4,
  "llm_free_savings_pct": 84.0
}
```

`llm_free_savings_pct` reflects what percentage of evaluations were handled locally (Tiers 1–3) without calling an external LLM.

---

### `GET /api/v1/evaluations`

List evaluation results with optional filtering.

**Query Parameters**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | integer | `50` | Max results (1–200) |
| `offset` | integer | `0` | Pagination offset |
| `evaluation_type` | string | — | Filter by type (e.g. `schema`, `embedding_similarity`) |
| `verdict` | string | — | Filter by verdict (`pass`, `warn`, `fail`) |

**Response 200**
```json
{
  "items": [
    {
      "eval_id": "...",
      "trace_id": "...",
      "span_id": "...",
      "evaluation_type": "embedding_similarity",
      "verdict": "pass",
      "score": 0.93,
      "tier_used": 2,
      "llm_call_made": false,
      "latency_ms": 9.8,
      "timestamp": "2026-04-01T12:00:01Z"
    }
  ],
  "total": 500,
  "limit": 50,
  "offset": 0
}
```

---

## Alerts

### `GET /api/v1/alerts`

List evaluation results with `warn` or `fail` verdicts (Phase 1 alert surface).

**Query Parameters**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | integer | `50` | Max results (1–200) |
| `offset` | integer | `0` | Pagination offset |

**Response 200** — paginated list of warn/fail evaluation results

---

## WebSockets

WebSocket connections stream Redis events in real time. Connect and listen — no messages need to be sent from the client.

### `WS /ws/traces`

Stream of new span events as they are ingested by the collector.

**Event format** — same fields as a span object.

---

### `WS /ws/alerts`

Stream of new alert events (`warn`/`fail` evaluation results).

---

### `WS /ws/evaluations`

Stream of all evaluation result events as they are produced by the eval engine.

---

### `WS /ws/graph/{session_id}`

Polls the agent graph for the given session every 500ms and pushes updates.

**Path Parameters**

| Parameter | Type | Description |
|-----------|------|-------------|
| `session_id` | UUID | Session to watch |

**Event format**
```json
{
  "event_type": "graph_update",
  "data": {
    "nodes": [...],
    "edges": [...],
    "anomalies": [...]
  }
}
```
