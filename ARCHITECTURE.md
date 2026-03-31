# PulseTrace — Architecture Reference

> Version: aligned with Launch Plan v4.0 · March 2026
> Status: Pre-implementation specification — no code exists yet

---

## 1. Executive Overview

PulseTrace is a self-hosted, open-source **Multi-Agent Observability Platform** for AI engineering
teams building production multi-agent systems. It instruments LangGraph, AutoGen, CrewAI, and
custom frameworks to provide real-time topology analysis, loop detection, cascading failure
attribution, per-agent cost tracking, and semantic evaluation — all within the customer's
infrastructure with zero data egress.

### Three Architectural Commitments


| Commitment                             | Implementation                                                                                                                                | Consequence                                                                                                            |
| -------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| **Cost-Efficient Hybrid Evaluation by Default** | 60–80% of evaluations run on local models or deterministic algorithms. Tier 4 LLM fallback is opt-in for open-ended quality tasks. | 60–80% cost reduction vs. LLM-as-judge. Real-time quality-based circuit breaking. Enterprise air-gap compatibility for Tiers 1–3. |
| **Framework-Agnostic Instrumentation** | Single OTel-native SDK interface with framework-specific adapters. Agent graph topology is the universal analysis unit across all frameworks. | One product across the entire multi-agent ecosystem, decoupled from any single framework's release cycle.              |
| **Single-Command Deployment**          | Full stack ships as a Docker Compose bundle with pre-quantized model bundle included. Zero ops configuration required.                        | Removes friction for individual contributors and small teams. No separate model download step.                         |


### Seven Failure Modes — Detection Summary


| Failure Mode                        | Detection Mechanism                                            | LLM Call? | Compute Cost            |
| ----------------------------------- | -------------------------------------------------------------- | --------- | ----------------------- |
| Inter-agent communication tracing   | SDK callbacks + OTel span capture                              | Never     | <1ms                    |
| Loop & deadlock detection           | Tier 1: DFS cycle; Tier 2: SHA-256 hash; Tier 3: MiniLM cosine | Never     | <1ms / <1ms / ~5ms      |
| Cascading failure analysis          | Schema validation + token Z-scores + embedding drift           | Never     | <10ms per output        |
| Per-agent cost attribution          | Token count arithmetic from span attributes                    | Never     | <0.1ms                  |
| Session-level degradation           | CUSUM + isolation forest + embedding drift                     | Never     | <5ms per session update |
| Protocol boundary opacity (MCP/A2A) | TraceContext propagation + schema compliance validation        | Never     | <1ms                    |
| Shared state failures | Context write/read/miss event tracking + stats | Never | <2ms per event |


---

## 2. System Architecture Diagram

Eight services, five data-flow paths: ingestion → streaming → analysis/evaluation → storage → dashboard.

```
  ┌─────────────────────────────────────────────────────────────────────────────┐
  │                         USER APPLICATION LAYER                               │
  │                                                                               │
  │  ┌─────────────────┐  ┌──────────────────────┐  ┌──────────────────────┐   │
  │  │ pulsetrace-core │  │ pulsetrace-langgraph  │  │ pulsetrace-autogen   │   │
  │  │  (base SDK)     │  │ (LangGraph callbacks) │  │ (AutoGen middleware) │...│
  │  └────────┬────────┘  └──────────┬────────────┘  └──────────┬───────────┘   │
  └───────────┼──────────────────────┼──────────────────────────┼───────────────┘
              │                      │   OTLP spans (gRPC/HTTP) │
              └──────────────────────┴──────────────────────────┘
                                              │
                              ┌───────────────▼───────────────┐
                              │    [1] Go Span Collector       │
                              │    goroutines · OTel native   │
                              │    protobuf wire format        │
                              │    SpanProcessor interface     │
                              │    :4317 gRPC  :4318 HTTP     │
                              └───────────────┬───────────────┘
                                              │  protobuf span batches
                                              ▼
                              ┌───────────────────────────────┐
                              │    [5] Redis Streams           │
                              │    pt:stream:spans             │
                              │    pt:stream:events            │
                              │    pt:stream:alerts            │
                              └──────┬──────────────┬──────────┘
                                     │              │
                       ┌─────────────▼──┐   ┌───────▼──────────────────────┐
                       │ [2] Agent Graph │   │  [3] Local Evaluation Engine │
                       │    Analyzer    │   │                               │
                       │                │   │  Tier 1 — deterministic       │
                       │  DFS cycle det.│   │  schema · token stats         │
                       │  SHA-256 state │   │  SHA-256 · CUSUM · iso-forest │
                       │  BFS cascade   │   │                               │
                       │  session FSM   │   │  Tier 2 — embeddings          │
                       └───────┬────────┘   │  all-MiniLM-L6-v2 (22MB)     │
                               │            │  all-mpnet-base-v2 (420MB)    │
                               │            │                               │
                               │            │  Tier 3 — NLI + Fact-Check    │
                               │            │  DeBERTa-v3-base (350MB)      │
                               │            │  MiniCheck-Flan-T5-Large      │
                               │            └──────────────┬────────────────┘
                               │                           │
                               └──────────────┬────────────┘
                                              │  writes
                                              ▼
                              ┌───────────────────────────────┐
                              │    [4] TimescaleDB             │
                              │    spans (hypertable)          │
                              │    workflow_traces             │
                              │    evaluation_results          │
                              │    agent_graphs                │
                              │    circuit_breaker_rules       │
                              └───────────────┬───────────────┘
                                              │  async SQL
                                              ▼
                              ┌───────────────────────────────┐
                              │    [6] FastAPI Server          │
                              │    REST  :8000/api/v1          │
                              │    WS    :8000/ws              │
                              └───────────────┬───────────────┘
                                              │  HTTP / WebSocket
                                              ▼
                              ┌───────────────────────────────┐
                              │    [7] React Dashboard         │
                              │    TypeScript SPA · :3000      │
                              │    6 views (see §3.8)          │
                              └───────────────────────────────┘

  Phase 2 ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄
  ┊  [8] Circuit Breaker API — subscribes to pt:stream:alerts;          ┊
  ┊      triggers halt / pause-and-alert / reroute on threshold         ┊
  ┊      violations (topology-based and quality-based)                  ┊
  ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄

  Phase 3 ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄
  ┊  eBPF Security Sidecar — optional Kubernetes-only privileged        ┊
  ┊  container; correlates kernel-level events with SDK-layer spans     ┊
  ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄

  Phase 3 ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄
  ┊  Optional Rust Hot-Path — if collector throughput exceeds     ┊
  ┊      >50M spans/week, critical ingestion path rewritten       ┊
  ┊      in Rust. Data-driven decision, not premature opt.        ┊
  ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄
```

---

## 3. Component Reference

### 3.1 Python Instrumentation SDKs

**Packages:** `pulsetrace-core`, `pulsetrace-langgraph`, `pulsetrace-autogen`, `pulsetrace-crewai`

Each SDK is a thin adapter that wraps framework-specific callback hooks and emits OTel spans
following the [GenAI SIG semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/).
Setup is one import and one decorator or context manager.


| Package                | Hook Mechanism                                 | Span Types Emitted                                       |
| ---------------------- | ---------------------------------------------- | -------------------------------------------------------- |
| `pulsetrace-core`      | Manual context manager; base exporter          | `llm_call`, `tool_call`, `custom`                        |
| `pulsetrace-langgraph` | `add_node` callback wrapper; state graph hooks | `llm_call`, `handoff`, `state_update`, `tool_call`       |
| `pulsetrace-autogen`   | `ConversableAgent` reply hook; group chat hook | `message_send`, `message_receive`, `handoff`, `llm_call` |
| `pulsetrace-crewai`    | `Task` and `Crew` lifecycle hooks              | `llm_call`, `tool_call`, `handoff`, `decision`           |
| `pulsetrace-openai-agents` | `Runner` and `Agent` lifecycle hooks | `llm_call`, `tool_call`, `handoff`, `decision` |


**Design constraints:**

- Zero framework modification — hooks only, no monkey-patching
- OTel exporter target configurable via `OTEL_EXPORTER_OTLP_ENDPOINT` (default: `http://localhost:4318`)
- Async-safe; no global state
- Payload capture opt-in via `PULSETRACE_CAPTURE_PAYLOADS=true`
- All SDK packages implement the `SpanEmitter` plugin protocol — no first-party framework gets special-cased treatment.

### 3.2 Go Span Collector

**Purpose:** High-throughput concurrent span ingestion. Chosen over Rust for Phase 1–2 to
maximize development velocity; Rust hot-path rewrite is a Phase 3 escape valve if throughput
demands justify it (>50M spans/week).

**Technology stack:** Go stable, goroutines for concurrent ingestion, `tonic`-equivalent gRPC
library, Protocol Buffers wire format, OTel Collector Go SDK patterns, `sync.Pool` for span
allocation recycling.

**Responsibilities:**

- Accept OTLP spans over gRPC (:4317) and HTTP/JSON (:4318)
- Validate span schema and drop malformed spans with structured error logging
- Batch spans into configurable windows (default: 100ms or 500 spans, whichever comes first)
- Serialize to protobuf and publish to Redis Streams (`pt:stream:spans`)
- Expose `/health` and `/metrics` (Prometheus format) endpoints
- Expose `SpanProcessor` plugin interface for custom analysis extensions

**SpanProcessor interface:**
```go
type SpanProcessor interface {
    OnSpan(ctx context.Context, span *Span) error
    Name() string
}
```

**Performance target:** Sustain 10,000 spans/second at <5ms P99 end-to-end latency from SDK emit
to Redis publish, on standard 2-core hardware. GC pauses mitigated via `sync.Pool` recycling.

**Phase timeline:** A Python placeholder collector ships in Phase 1 Month 1. The Go collector
replaces it in Phase 1 Month 3–5 with no API or protocol changes.

**Phase 3 note:** If sustained throughput exceeds 50M spans/week and GC pauses cause measurable
span drops, the critical ingestion path will be rewritten in Rust. This is a data-driven
decision tracked via `/metrics`.

### 3.3 Agent Graph Analyzer

**Purpose:** Real-time topological analysis of agent interaction graphs as spans arrive.

**Core algorithms:**


| Algorithm                         | Failure Mode Detected                        | Complexity                |
| --------------------------------- | -------------------------------------------- | ------------------------- |
| DFS cycle detection               | Topological loops (Agent A → B → A)          | O(V+E) per new edge       |
| SHA-256 state hash comparison     | Semantic stalls (same state, different path) | O(1) per span             |
| BFS cascading failure attribution | Root-cause tracing through error propagation | O(V+E) per failure event  |
| Session state machine (FSM)       | Session-level degradation patterns           | O(1) per state transition |


**Outputs:**

- `AgentGraph` snapshots written to TimescaleDB `agent_graphs` table
- Loop detection events published to `pt:stream:alerts`
- Cascading failure attribution written to `evaluation_results` table

### 3.4 Hybrid Evaluation Engine

**Purpose:** Cost-efficient hybrid semantic evaluation covering all seven failure modes. 60–80%
of evaluations run on local models or deterministic algorithms. Tier 4 LLM fallback is opt-in
for open-ended quality tasks requiring reasoning beyond local model capability. First-class
architectural component, not a plugin.

#### Three-Tier Evaluation Pipeline

```
  incoming span or agent event
          │
          ▼
  ┌────────────────────────────────────────────────────┐
  │  TIER 1 — Deterministic                always runs  │
  │                                                      │
  │  • JSON Schema / Pydantic validation                 │
  │  • Token count statistics (Z-scores, CUSUM)          │
  │  • SHA-256 state hash comparison                     │
  │  • Isolation forest (session feature vectors)        │
  │                                         latency <1ms │
  └──────────────────────────┬─────────────────────────┘
                             │ inconclusive?
                             ▼
  ┌────────────────────────────────────────────────────┐
  │  TIER 2 — Lightweight Embeddings         on-demand  │
  │                                                      │
  │  • all-MiniLM-L6-v2 (22MB) — cosine similarity      │
  │  • all-mpnet-base-v2 (420MB) — quality baselines     │
  │  • semantic drift detection across session           │
  │                                      latency 5–15ms  │
  └──────────────────────────┬─────────────────────────┘
                             │ inconclusive + Tier 3 enabled?
                             ▼
  ┌────────────────────────────────────────────────────┐
  │  TIER 3 — NLI + Fact-Checking             opt-in   │
  │                                                      │
  │  • DeBERTa-v3-base (350MB)                           │
  │    entailment: "does output follow from context?"    │
  │  • MiniCheck-Flan-T5-Large (770MB)                   │
  │    RAG faithfulness: claim-document grounding        │
  │                                     latency 20–80ms  │
  └──────────────────────────────────────────────────────┘
                             │ inconclusive + Tier 4 enabled?
                             ▼
  ┌────────────────────────────────────────────────────┐
  │  TIER 4 — LLM Fallback                   opt-in   │
  │                                                      │
  │  • User-configured: GPT-4o, Claude, etc.            │
  │  • Tasks: open-ended quality, rubric scoring,        │
  │    mathematical fact-checking, complex reasoning     │
  │  • Configured via PULSETRACE_EVAL_LLM_FALLBACK_KEY  │
  │                                    latency 500ms–3s  │
  └──────────────────────────────────────────────────────┘
          │
          ▼
  EvaluationResult { score, confidence, verdict, tier_used, latency_ms }
```

**Model bundle specification:**


| Model                                | Quantized Size | CPU Inference | Primary Task                               |
| ------------------------------------ | -------------- | ------------- | ------------------------------------------ |
| `all-MiniLM-L6-v2`                   | 22 MB          | ~5ms/pair     | Loop convergence, output drift, redundancy |
| `all-mpnet-base-v2`                  | 420 MB         | ~15ms/pair    | Production quality baselines               |
| `DeBERTa-v3-base`                    | 350 MB         | ~20–40ms/pair CPU | NLI entailment                         |
| `MiniCheck-Flan-T5-Large`            | 770 MB         | ~80ms/claim CPU   | Fact-checking/grounding (CPU-viable)   |
| scikit-learn statistical models      | <1 MB          | <1ms          | Isolation forest, CUSUM, Z-scores          |

> **Note:** bespoke-minicheck-7B (7B params, GPU-required) available as optional upgrade for users with NVIDIA hardware.

**Total bundle:** ~42MB (Tier 1–2 only, Phase 1); ~1.56GB (full bundle, Phase 2+)

**Tier max configuration:**

```
PULSETRACE_EVAL_TIER_MAX=1   # deterministic only
PULSETRACE_EVAL_TIER_MAX=2   # default — embeddings active, NLI skipped
PULSETRACE_EVAL_TIER_MAX=3   # full NLI bundle (requires Tier 3 container)
PULSETRACE_EVAL_TIER_MAX=4   # enable LLM fallback (requires PULSETRACE_EVAL_LLM_FALLBACK_KEY)
PULSETRACE_EVAL_LLM_FALLBACK_KEY=sk-...  # user-provided LLM API key
```

**Failure mode coverage:**


| Failure Mode                    | Tier 1                         | Tier 2                   | Tier 3                          | Tier 4                          |
| ------------------------------- | ------------------------------ | ------------------------ | ------------------------------- | ------------------------------- |
| Loop detection — topological    | DFS cycle detection            | —                        | —                               | —                               |
| Loop detection — semantic stall | SHA-256 state hash             | —                        | —                               | —                               |
| Loop detection — convergence    | —                              | MiniLM cosine similarity | —                               | —                               |
| Cascading failure attribution   | Schema + token Z-score         | Embedding drift          | DeBERTa-v3-base entailment      | —                               |
| Token cost attribution          | Arithmetic on span attrs       | —                        | —                               | —                               |
| Session-level degradation       | CUSUM + isolation forest       | mpnet drift over session | —                               | —                               |
| RAG faithfulness (Phase 3)      | BM25 relevance                 | mpnet chunk-query sim    | MiniCheck-Flan-T5-Large         | —                               |
| MCP protocol compliance         | Schema validation vs. manifest | —                        | —                               | —                               |
| Open-ended quality              | —                              | —                        | —                               | Rubric scoring, mathematical fact-checking, complex reasoning |


### 3.5 Plugin Architecture

Three-layer plugin model enabling custom extensions without forking PulseTrace.

#### Layer 1 — SDK SpanEmitter Protocol (Python)

All first-party framework SDKs implement `SpanEmitter`. Third-party instrumentation packages
implement the same protocol for drop-in compatibility.

```python
class SpanEmitter(Protocol):
    def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None: ...
    def on_message(self, ctx: TraceContext, msg: AgentEvent) -> None: ...
    def on_tool_call(self, ctx: TraceContext, span: Span) -> None: ...
    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None: ...
```

**Stability guarantee:** Semver-stable from Day 1. Additive changes only in minor versions.
Breaking changes require a major version bump with a migration guide.

#### Layer 2 — Collector SpanProcessor Interface (Go)

Custom processors registered at collector startup via `pulsetrace.config.yaml`. Enables
in-pipeline span enrichment, filtering, and fan-out to custom destinations.

**Discoverability:** GitHub topic tag `pulsetrace-plugin`. No managed registry until 10+ plugins.

#### Layer 3 — Dashboard Component Registry (React)

Named extension slots registered via `pulsetrace.config.js` manifest:

| Slot | Description |
|------|-------------|
| `agent.detail.sidebar` | Custom panel in agent detail drawer |
| `trace.timeline.annotation` | Annotations overlaid on trace timeline |
| `graph.node.overlay` | Custom badges/overlays on graph nodes |
| `dashboard.tab` | New top-level dashboard view |

### 3.6 Storage Backend

#### TimescaleDB (PostgreSQL + TimescaleDB extension)

All high-volume time-series tables are created as hypertables (automatically partitioned by time).
Static configuration tables use standard PostgreSQL.


| Table                    | Hypertable? | Partition Column | Retention                       |
| ------------------------ | ----------- | ---------------- | ------------------------------- |
| `spans`                  | Yes         | `start_time`     | Configurable (default: 30 days) |
| `agent_events`           | Yes         | `timestamp`      | Configurable                    |
| `workflow_traces`        | Yes         | `start_time`     | Configurable                    |
| `evaluation_results`     | Yes         | `timestamp`      | Configurable                    |
| `circuit_breaker_events` | Yes         | `triggered_at`   | Configurable                    |
| `agent_graphs`           | No          | —                | Soft-deleted on session expiry  |
| `circuit_breaker_rules`  | No          | —                | Permanent                       |


#### Redis Streams Key Schema

```
pt:stream:spans                    # incoming span stream (collector → analyzer)
pt:stream:events                   # agent lifecycle event stream
pt:stream:eval_results             # evaluation results stream (eval engine → API)
pt:stream:alerts                   # circuit breaker alert stream

pt:graph:{session_id}              # JSON — current agent graph snapshot
pt:session:{session_id}:hashes     # Sorted Set — SHA-256 state hashes (TTL: session + 1h)
pt:session:{session_id}:stats      # Hash — CUSUM state, rolling means, stdev
pt:trace:{trace_id}:span_ids       # List — ordered span IDs for a trace
pt:cb:state:{rule_id}:{trace_id}   # Hash — per-rule evaluation state for circuit breakers
pt:kv:model_bundle_version         # String — current model bundle semver
```

> **Phase 3 — ClickHouse Cloud Migration:** When weekly span volume exceeds ~50M, TimescaleDB is replaced by ClickHouse Cloud (starting with managed service, $300 free credits, per-minute billing). A dual-write adapter with zero-downtime migration script ships in Phase 3. The Langfuse/ClickHouse acquisition (January 2026) validates this storage architecture. During Phase 1–2, TimescaleDB with hypertables handles all volume requirements.

### 3.7 FastAPI REST/WebSocket Server

**Technology:** Python 3.11+, FastAPI, SQLAlchemy async (asyncpg), Pydantic v2, Redis async client.

**Responsibilities:**

- Serve the React SPA static build
- Expose REST API for dashboard data retrieval
- Push real-time updates to dashboard clients via WebSocket
- Bridge `pt:stream:eval_results` and `pt:stream:alerts` to WebSocket subscribers
- Optional API key authentication middleware

### 3.8 React + TypeScript Dashboard

Six views, all served from a single-page application at `:3000`.


| View                  | Primary Data Source                                           | Real-time?                    |
| --------------------- | ------------------------------------------------------------- | ----------------------------- |
| **Agent Graph**       | `GET /api/v1/traces/{id}/graph` + `WS /ws/graph/{session_id}` | Yes — live node/edge updates  |
| **Trace Timeline**    | `GET /api/v1/traces/{id}/spans`                               | No — on-demand load           |
| **Failure Analysis**  | `GET /api/v1/traces/{id}/evaluations`                         | No — on-demand load           |
| **Loop Alerts**       | `WS /ws/alerts` + `GET /api/v1/alerts`                        | Yes — live alert feed         |
| **Cost Attribution**  | `GET /api/v1/sessions/{id}` + agent breakdown                 | No — on-demand load           |
| **Session Analytics** | `GET /api/v1/sessions` + rolling metrics                      | Partial — refresh on interval |


### 3.9 Circuit Breaker API (Phase 2)

Subscribes to `pt:stream:alerts` and the evaluation results stream. Evaluates configured rules
against incoming events and dispatches actions.

**Trigger types:**

- `loop` — any tier of loop detection fires
- `cost_overrun` — cumulative trace cost exceeds budget threshold
- `stall` — agent produces no output for N seconds
- `error_rate` — error span ratio exceeds threshold over sliding window
- `quality_threshold` — evaluation score (faithfulness, entailment) drops below threshold for
N consecutive outputs from the same agent *(requires Tier 2 or Tier 3 eval engine)*

**Actions:** `halt` | `pause_and_alert` | `reroute` (to a fallback graph ID)

**Alert channels:** Slack webhook, email, generic HTTP webhook.

### 3.10 MCP/A2A Tracing Layer (Phase 2)

**Client-side (Phase 1):** `pulsetrace-core` injects W3C `traceparent` header into outbound MCP
tool requests. Request payload, schema, invocation metadata captured as span attributes.

**Server-side (Phase 2):** A companion MCP server instrumentation library extracts trace context,
executes the tool as a child span, and emits capability validation and execution outcome events.

**A2A delegation (Phase 2):** Cross-framework traces via the A2A protocol with unified agent graph
rendering across framework boundaries.

**Protocol compliance validation:** Each MCP tool invocation span is validated against the
capability manifest (JSON Schema) declared by the MCP server. Schema violations are flagged as
Tier 1 evaluation events.

### 3.11 eBPF Security Sidecar (Phase 3)

Optional, Kubernetes-only, privileged container. Complements (does not replace) SDK instrumentation.

- Uses `libbpf` and BPF CO-RE for kernel version portability
- Captures: `execve`, `open`, network socket events, file descriptor operations
- Correlates kernel events with SDK-layer spans via shared `trace_id` context propagation
- Feeds AISPM (AI Security Posture Management) risk scoring pipeline
- Requires explicit opt-in (`PULSETRACE_EBPF_ENABLED=true`) and privileged pod security context

---

## 4. Core Data Models

All models defined in Python using Pydantic v2. These are the canonical schema — Rust structs
and SQL tables are derived from these definitions.

```python
from __future__ import annotations
from datetime import datetime
from typing import Literal, Optional
from uuid import UUID
from pydantic import BaseModel, Field


class Span(BaseModel):
    span_id: UUID
    trace_id: UUID
    parent_span_id: Optional[UUID] = None
    session_id: UUID
    agent_id: str
    agent_name: str
    agent_role: Optional[str] = None          # "planner", "executor", "critic", etc.
    framework: Literal["langgraph", "autogen", "crewai", "mcp", "custom"]
    operation_type: Literal[
        "llm_call", "tool_call", "handoff", "message_send",
        "message_receive", "state_update", "decision"
    ]
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_ms: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    model: Optional[str] = None               # e.g. "gpt-4o", "claude-sonnet-4-6"
    cost_usd: Optional[float] = None
    input_payload: Optional[dict] = None      # redacted if PULSETRACE_REDACT_PAYLOADS=true
    output_payload: Optional[dict] = None
    status: Literal["ok", "error", "timeout"] = "ok"
    error_message: Optional[str] = None
    otel_attributes: dict = Field(default_factory=dict)


class AgentEvent(BaseModel):
    event_id: UUID
    span_id: UUID
    trace_id: UUID
    session_id: UUID
    agent_id: str
    event_type: Literal[
        "start", "stop", "handoff", "tool_invoke",
        "message_send", "message_receive", "state_update", "error"
    ]
    timestamp: datetime
    payload: dict = Field(default_factory=dict)
    target_agent_id: Optional[str] = None    # populated for handoff events


class WorkflowTrace(BaseModel):
    trace_id: UUID
    session_id: UUID
    workflow_name: Optional[str] = None
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_ms: Optional[float] = None
    total_cost_usd: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    agent_count: int = 0
    span_count: int = 0
    status: Literal["running", "completed", "failed", "timed_out"] = "running"
    failure_mode: Optional[Literal[
        "loop", "cascade", "stall", "cost_overrun", "schema_violation"
    ]] = None
    evaluation_summary: Optional[dict] = None


class EvaluationResult(BaseModel):
    result_id: UUID
    span_id: UUID
    trace_id: UUID
    evaluation_type: Literal[
        "loop_topological", "loop_semantic_stall", "loop_convergence",
        "cascading_failure", "cost_anomaly", "session_degradation",
        "faithfulness", "mcp_compliance", "quality_regression"
    ]
    tier_used: Literal[1, 2, 3]
    score: float                              # 0.0 – 1.0
    confidence: float                         # 0.0 – 1.0
    verdict: Literal["pass", "warn", "fail", "unknown"]
    details: dict = Field(default_factory=dict)
    model_used: Optional[str] = None          # always None for Tier 1
    latency_ms: float = 0.0
    timestamp: datetime
    llm_call_made: bool = False               # always False; tracked for audit


class AgentNode(BaseModel):
    agent_id: str
    agent_name: str
    agent_role: Optional[str] = None
    framework: str
    span_count: int = 0
    total_cost_usd: float = 0.0
    evaluation_scores: dict[str, float] = Field(default_factory=dict)


class AgentEdge(BaseModel):
    source_agent_id: str
    target_agent_id: str
    edge_type: Literal["handoff", "tool_call", "message"]
    span_id: UUID
    timestamp: datetime
    traversal_count: int = 1


class AgentGraph(BaseModel):
    graph_id: UUID
    session_id: UUID
    trace_id: UUID
    nodes: list[AgentNode] = Field(default_factory=list)
    edges: list[AgentEdge] = Field(default_factory=list)
    has_cycle: bool = False
    cycle_paths: list[list[str]] = Field(default_factory=list)  # list of agent_id paths
    last_updated: datetime


class CircuitBreakerRule(BaseModel):
    rule_id: UUID
    rule_name: str
    description: Optional[str] = None
    trigger_type: Literal[
        "loop", "cost_overrun", "stall", "error_rate", "quality_threshold"
    ]
    condition: dict                           # e.g. {"metric": "faithfulness", "op": "<", "threshold": 0.6, "consecutive": 3}
    action: Literal["halt", "pause_and_alert", "reroute"]
    reroute_graph_id: Optional[UUID] = None  # required when action == "reroute"
    alert_channels: list[str] = Field(default_factory=list)
    enabled: bool = True
    created_at: datetime
    updated_at: datetime
```

---

## 5. Storage Schema

### 5.1 TimescaleDB DDL

```sql
-- ─────────────────────────────────────────────────────────────────────────────
-- SPANS hypertable — base unit of tracing
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE spans (
    span_id          UUID        PRIMARY KEY,
    trace_id         UUID        NOT NULL,
    parent_span_id   UUID,
    session_id       UUID        NOT NULL,
    agent_id         TEXT        NOT NULL,
    agent_name       TEXT        NOT NULL,
    agent_role       TEXT,
    framework        TEXT        NOT NULL,
    operation_type   TEXT        NOT NULL,
    start_time       TIMESTAMPTZ NOT NULL,
    end_time         TIMESTAMPTZ,
    duration_ms      FLOAT,
    input_tokens     INTEGER,
    output_tokens    INTEGER,
    model            TEXT,
    cost_usd         NUMERIC(12, 8),
    input_payload    JSONB,
    output_payload   JSONB,
    status           TEXT        NOT NULL DEFAULT 'ok',
    error_message    TEXT,
    otel_attributes  JSONB       NOT NULL DEFAULT '{}'
);
SELECT create_hypertable('spans', 'start_time');
CREATE INDEX ON spans (trace_id, start_time DESC);
CREATE INDEX ON spans (session_id, start_time DESC);
CREATE INDEX ON spans (agent_id, start_time DESC);
CREATE INDEX ON spans (status, start_time DESC) WHERE status != 'ok';

-- ─────────────────────────────────────────────────────────────────────────────
-- AGENT_EVENTS hypertable — agent lifecycle events
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE agent_events (
    event_id         UUID        PRIMARY KEY,
    span_id          UUID        REFERENCES spans(span_id),
    trace_id         UUID        NOT NULL,
    session_id       UUID        NOT NULL,
    agent_id         TEXT        NOT NULL,
    event_type       TEXT        NOT NULL,
    timestamp        TIMESTAMPTZ NOT NULL,
    payload          JSONB       NOT NULL DEFAULT '{}',
    target_agent_id  TEXT
);
SELECT create_hypertable('agent_events', 'timestamp');
CREATE INDEX ON agent_events (trace_id, timestamp DESC);
CREATE INDEX ON agent_events (agent_id, event_type, timestamp DESC);

-- ─────────────────────────────────────────────────────────────────────────────
-- WORKFLOW_TRACES hypertable — aggregated per-trace summary
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE workflow_traces (
    trace_id             UUID        PRIMARY KEY,
    session_id           UUID        NOT NULL,
    workflow_name        TEXT,
    start_time           TIMESTAMPTZ NOT NULL,
    end_time             TIMESTAMPTZ,
    duration_ms          FLOAT,
    total_cost_usd       NUMERIC(12, 6) NOT NULL DEFAULT 0,
    total_input_tokens   INTEGER     NOT NULL DEFAULT 0,
    total_output_tokens  INTEGER     NOT NULL DEFAULT 0,
    agent_count          INTEGER     NOT NULL DEFAULT 0,
    span_count           INTEGER     NOT NULL DEFAULT 0,
    status               TEXT        NOT NULL DEFAULT 'running',
    failure_mode         TEXT,
    evaluation_summary   JSONB
);
SELECT create_hypertable('workflow_traces', 'start_time');
CREATE INDEX ON workflow_traces (session_id, start_time DESC);
CREATE INDEX ON workflow_traces (failure_mode, start_time DESC)
    WHERE failure_mode IS NOT NULL;

-- ─────────────────────────────────────────────────────────────────────────────
-- EVALUATION_RESULTS hypertable — per-span evaluation output
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE evaluation_results (
    result_id        UUID        PRIMARY KEY,
    span_id          UUID        REFERENCES spans(span_id),
    trace_id         UUID        NOT NULL,
    evaluation_type  TEXT        NOT NULL,
    tier_used        INTEGER     NOT NULL CHECK (tier_used IN (1, 2, 3)),
    score            FLOAT       NOT NULL CHECK (score BETWEEN 0 AND 1),
    confidence       FLOAT       NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    verdict          TEXT        NOT NULL CHECK (verdict IN ('pass','warn','fail','unknown')),
    details          JSONB       NOT NULL DEFAULT '{}',
    model_used       TEXT,
    latency_ms       FLOAT       NOT NULL DEFAULT 0,
    timestamp        TIMESTAMPTZ NOT NULL,
    llm_call_made    BOOLEAN     NOT NULL DEFAULT FALSE
);
SELECT create_hypertable('evaluation_results', 'timestamp');
CREATE INDEX ON evaluation_results (trace_id, evaluation_type, timestamp DESC);
CREATE INDEX ON evaluation_results (verdict, timestamp DESC) WHERE verdict != 'pass';

-- ─────────────────────────────────────────────────────────────────────────────
-- AGENT_GRAPHS — graph snapshots (not time-series)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE agent_graphs (
    graph_id      UUID        PRIMARY KEY,
    session_id    UUID        NOT NULL,
    trace_id      UUID        NOT NULL,
    nodes         JSONB       NOT NULL DEFAULT '[]',
    edges         JSONB       NOT NULL DEFAULT '[]',
    has_cycle     BOOLEAN     NOT NULL DEFAULT FALSE,
    cycle_paths   JSONB       NOT NULL DEFAULT '[]',
    last_updated  TIMESTAMPTZ NOT NULL
);
CREATE INDEX ON agent_graphs (session_id, last_updated DESC);
CREATE INDEX ON agent_graphs (trace_id);
CREATE INDEX ON agent_graphs (has_cycle) WHERE has_cycle = TRUE;

-- ─────────────────────────────────────────────────────────────────────────────
-- CIRCUIT_BREAKER_RULES — Phase 2
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE circuit_breaker_rules (
    rule_id        UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_name      TEXT        NOT NULL UNIQUE,
    description    TEXT,
    trigger_type   TEXT        NOT NULL,
    condition      JSONB       NOT NULL,
    action         TEXT        NOT NULL CHECK (action IN ('halt','pause_and_alert','reroute')),
    reroute_graph_id UUID,
    alert_channels JSONB       NOT NULL DEFAULT '[]',
    enabled        BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- CIRCUIT_BREAKER_EVENTS hypertable — Phase 2
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE circuit_breaker_events (
    event_id       UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_id        UUID        REFERENCES circuit_breaker_rules(rule_id),
    trace_id       UUID        NOT NULL,
    session_id     UUID        NOT NULL,
    triggered_at   TIMESTAMPTZ NOT NULL,
    action_taken   TEXT        NOT NULL,
    trigger_details JSONB      NOT NULL DEFAULT '{}'
);
SELECT create_hypertable('circuit_breaker_events', 'triggered_at');
```

### 5.2 Redis Stream Message Schemas

```jsonc
// pt:stream:spans message
{
  "span_id": "uuid",
  "trace_id": "uuid",
  "session_id": "uuid",
  "agent_id": "string",
  "framework": "langgraph|autogen|crewai|mcp|custom",
  "operation_type": "llm_call|tool_call|handoff|...",
  "start_time": "ISO-8601",
  "status": "ok|error|timeout",
  "input_tokens": 0,
  "output_tokens": 0,
  "cost_usd": 0.0
}

// pt:stream:alerts message
{
  "alert_id": "uuid",
  "alert_type": "loop_detected|cascade_failure|cost_overrun|quality_threshold",
  "severity": "warn|critical",
  "trace_id": "uuid",
  "session_id": "uuid",
  "agent_id": "string",
  "evaluation_type": "string",
  "score": 0.0,
  "verdict": "warn|fail",
  "details": {},
  "timestamp": "ISO-8601"
}

// pt:stream:eval_results message
{
  "result_id": "uuid",
  "span_id": "uuid",
  "trace_id": "uuid",
  "evaluation_type": "string",
  "tier_used": 1,
  "score": 0.0,
  "confidence": 0.0,
  "verdict": "pass|warn|fail|unknown",
  "latency_ms": 0.0,
  "timestamp": "ISO-8601"
}
```

---

## 6. API Surface

### 6.1 REST Endpoints

```
GET    /api/v1/health                        — liveness + readiness check
GET    /api/v1/status                        — eval engine status, model bundle version

GET    /api/v1/traces                        — list traces (paginated, filterable by session/status/time)
GET    /api/v1/traces/{trace_id}             — get trace summary
GET    /api/v1/traces/{trace_id}/spans       — get all spans for a trace
GET    /api/v1/traces/{trace_id}/graph       — get AgentGraph snapshot for a trace
GET    /api/v1/traces/{trace_id}/evaluations — get all EvaluationResults for a trace

POST   /api/v1/ingest/spans                  — bulk span ingest (SDK HTTP fallback)

GET    /api/v1/sessions                      — list sessions (paginated)
GET    /api/v1/sessions/{session_id}         — get session summary + rolling stats
GET    /api/v1/sessions/{session_id}/traces  — list traces in a session

GET    /api/v1/agents                        — list all observed agents (across sessions)
GET    /api/v1/agents/{agent_id}/history     — get agent cost/quality history

GET    /api/v1/evaluations                   — list evaluation results (filterable by type/verdict)
GET    /api/v1/evaluations/summary           — aggregate stats (eval counts, LLM-free savings)

GET    /api/v1/alerts                        — list alerts (paginated, filterable)

# Phase 2 — Circuit Breaker
GET    /api/v1/circuit-breakers              — list rules
POST   /api/v1/circuit-breakers              — create rule
GET    /api/v1/circuit-breakers/{rule_id}    — get rule
PUT    /api/v1/circuit-breakers/{rule_id}    — update rule
DELETE /api/v1/circuit-breakers/{rule_id}    — delete rule
GET    /api/v1/circuit-breakers/events       — list trigger history
```

### 6.2 WebSocket Endpoints

```
WS /ws/traces                — live stream of new WorkflowTrace events
WS /ws/graph/{session_id}    — live AgentGraph node/edge updates for a session
WS /ws/alerts                — live circuit breaker alert feed
WS /ws/evaluations           — live EvaluationResult stream
```

All WebSocket connections send JSON messages with an `event_type` discriminator field.
Clients may send `{"action": "subscribe", "filter": {...}}` to scope the stream.

---

## 7. Deployment Topology

### 7.1 Docker Compose Service Graph

```
  docker compose up --profile core
  ┌────────────────────────────────────────────────────────────────────────┐
  │                        pulsetrace-network (bridge)                      │
  │                                                                          │
  │  ┌──────────────────────────┐    ┌──────────────────────────┐          │
  │  │   timescaledb            │    │   redis                  │          │
  │  │   image: timescale/...   │    │   image: redis:7-alpine  │          │
  │  │   port: 5432             │    │   port: 6379             │          │
  │  │   volume: pgdata         │    │   volume: redisdata      │          │
  │  └────────────┬─────────────┘    └────────────┬─────────────┘          │
  │               │                               │                         │
  │               └──────────────┬────────────────┘                         │
  │                              │ (health-checked)                         │
  │                              ▼                                           │
  │  ┌──────────────────────────────────────────────────────────────────┐  │
  │  │  collector         analyzer          eval-engine                  │  │
  │  │  Rust binary       Python service    Python service (Tier 1+2)    │  │
  │  │  :4317 :4318       (internal)        (internal)                   │  │
  │  └────────────────────────────┬─────────────────────────────────────┘  │
  │                               │ writes to timescaledb + redis          │
  │                               ▼                                         │
  │  ┌──────────────────────────┐                                          │
  │  │   api                    │                                          │
  │  │   FastAPI service        │                                          │
  │  │   :8000                  │                                          │
  │  └────────────┬─────────────┘                                          │
  │               │ serves static build                                     │
  │               ▼                                                         │
  │  ┌──────────────────────────┐                                          │
  │  │   dashboard              │                                          │
  │  │   nginx + React SPA      │                                          │
  │  │   :3000                  │                                          │
  │  └──────────────────────────┘                                          │
  │                                                                          │
  │  Optional profiles:                                                     │
  │  --profile tier3   → eval-engine-tier3 (DeBERTa + minicheck, ~1.1GB)   │
  │  --profile slim    → excludes all model containers (tracing only)       │
  └────────────────────────────────────────────────────────────────────────┘
```

### 7.2 Environment Variables


| Variable                         | Default                                                        | Description                                                  |
| -------------------------------- | -------------------------------------------------------------- | ------------------------------------------------------------ |
| `PULSETRACE_DB_URL`              | `postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace` | TimescaleDB connection                                       |
| `PULSETRACE_REDIS_URL`           | `redis://redis:6379/0`                                         | Redis connection                                             |
| `PULSETRACE_EVAL_TIER_MAX`       | `2`                                                            | Max evaluation tier: `1`, `2`, or `3`                        |
| `PULSETRACE_COLLECTOR_GRPC_PORT` | `4317`                                                         | Span collector gRPC port                                     |
| `PULSETRACE_COLLECTOR_HTTP_PORT` | `4318`                                                         | Span collector HTTP port                                     |
| `PULSETRACE_API_PORT`            | `8000`                                                         | FastAPI server port                                          |
| `PULSETRACE_DASHBOARD_PORT`      | `3000`                                                         | React dashboard port                                         |
| `PULSETRACE_LOG_LEVEL`           | `info`                                                         | `debug` / `info` / `warn` / `error`                          |
| `PULSETRACE_REDACT_PAYLOADS`     | `false`                                                        | Redact `input_payload` and `output_payload` in storage       |
| `PULSETRACE_MAX_PAYLOAD_SIZE_KB` | `64`                                                           | Max payload size stored per span (larger payloads truncated) |
| `PULSETRACE_RETENTION_DAYS`      | `30`                                                           | TimescaleDB hypertable retention policy                      |
| `PULSETRACE_API_KEY`             | *(unset)*                                                      | Optional API key for authentication middleware               |
| `PULSETRACE_SLIM_MODE`           | `false`                                                        | Exclude all model containers (tracing features only)         |
| `PULSETRACE_MODEL_BUNDLE_PATH`   | `/opt/pulsetrace/models`                                       | Override model bundle directory                              |
| `PULSETRACE_CAPTURE_PAYLOADS`    | `false`                                                        | Enable SDK payload capture (set in application env)          |
| `PULSETRACE_OTEL_ENDPOINT`       | `http://collector:4318`                                        | OTLP exporter target (set in application env)                |


---

## 8. Security & Privacy Design

### Data Residency

All trace data, evaluation results, and model inference remain within the customer's infrastructure.
No telemetry, no usage reporting, no external API calls by default. The only outbound network
traffic is alert webhooks when explicitly configured by the operator.

### Content Redaction

When `PULSETRACE_REDACT_PAYLOADS=true`, `input_payload` and `output_payload` fields are replaced
with `{"redacted": true, "size_bytes": N}` before storage. Token counts and cost attribution are
computed before redaction and are unaffected. This mode is recommended for production deployments
handling regulated data.

### Authentication

PulseTrace ships without authentication by default (suitable for local development). In production,
enable `PULSETRACE_API_KEY` for API key-based authentication on all REST and WebSocket endpoints.
JWT middleware is planned for Phase 2 Pro Cloud.

### Model Licensing

All bundled models use Apache 2.0 licenses, which are compatible with the PulseTrace MIT license
and permit commercial use. Verify before any license change:

- `all-MiniLM-L6-v2` — Apache 2.0 (sentence-transformers)
- `all-mpnet-base-v2` — Apache 2.0 (sentence-transformers)
- `DeBERTa-v3-base` — Apache 2.0 (confirm before Phase 2 release)
- `MiniCheck-Flan-T5-Large` — Apache 2.0 (confirm before Phase 2 release)

### Air-Gap Deployment

The full model bundle ships inside the container image. There are no model registry calls,
no Hugging Face Hub requests, and no external model downloads at container startup. Air-gapped
deployments pull the Docker image from a private registry and run entirely offline.

### Eval Audit Trail

`llm_call_made` is explicitly stored as `FALSE` in every `EvaluationResult` row and is
non-nullable. This provides an auditable record that all evaluations were performed locally.

---

## 9. Performance SLOs

### Evaluation Engine Latency Targets


| Tier                         | P50    | P99    | Measurement                  |
| ---------------------------- | ------ | ------ | ---------------------------- |
| Tier 1 — Deterministic       | <0.5ms | <1ms   | Per span, on 4-core CPU      |
| Tier 2 — Embeddings (MiniLM) | <5ms   | <15ms  | Per span pair, on 4-core CPU |
| Tier 3 — NLI + Fact-Checking | 20ms | 80ms | Per span pair on 4-core CPU (DeBERTa-v3-base: 20–40ms; MiniCheck-Flan-T5-Large: ~80ms/claim) |
| Tier 4 — LLM Fallback        | 500ms | 3s  | Depends on external LLM API |


### Ingestion Throughput Target


| Metric                                 | Target              |
| -------------------------------------- | ------------------- |
| Sustained ingestion rate               | 10,000 spans/second |
| Span ingestion latency (SDK → Redis)   | <5ms P99            |
| Memory footprint (Go collector idle)   | <50MB RSS           |


### Dashboard Latency Targets


| Operation                           | Target                   |
| ----------------------------------- | ------------------------ |
| Initial dashboard load              | <2s                      |
| Trace list query (30-day window)    | <500ms                   |
| Agent graph render (up to 50 nodes) | <300ms                   |
| WebSocket update delivery           | <100ms after event write |


---

## 10. Phase Roadmap Summary

### Phase 1 — Core Product (Months 1–5)

Ship open-source multi-agent trace collector with Tier 1 + Tier 2 local evaluation engine,
self-hosted dashboard, and Docker Compose deployment. First tool to offer cost-efficient hybrid
semantic evaluation out of the box.

**Ships:** `pulsetrace-core`, `pulsetrace-langgraph`, `pulsetrace-autogen`, `pulsetrace-crewai`,
`pulsetrace-openai-agents` SDKs on PyPI; Python placeholder collector → Go collector (Month 3–5);
Agent Graph Analyzer (DFS + SHA-256 + MiniLM); Eval Engine Tier 1 + Tier 2; TimescaleDB + Redis
storage; FastAPI server; React dashboard (6 views); Docker Compose; basic MCP client-side tracing;
OTel GenAI SIG compliance; Plugin architecture documentation.

### Phase 2 — Advanced Features (Months 5–10)

Add MCP/A2A cross-boundary tracing, quality-based circuit breaking, Tier 3 NLI evaluation,
Tier 4 LLM fallback, routing recommendations, and Pro Cloud offering.

**Ships:** Full MCP/A2A server-side instrumentation; Circuit Breaker API (topology + quality
triggers); Eval Engine Tier 3 (`DeBERTa-v3-base` + `MiniCheck-Flan-T5-Large`); Tier 4 LLM
fallback (opt-in, documented tasks only); pre-execution cost prediction; routing recommendations;
budget governance; billing infrastructure for Pro Cloud.

### Phase 3 — Enterprise/RAG (Months 10–16)

Add RAG quality monitoring, AISPM security governance, optional eBPF sidecar, ClickHouse migration,
shared state debugging, and enterprise compliance readiness.

**Ships:** RAG faithfulness pipeline (BM25 + `MiniCheck-Flan-T5-Large` + named entity overlap);
AISPM risk scoring (0–1000); eBPF security sidecar (Kubernetes, opt-in); ClickHouse Cloud migration
with dual-write adapter; Shared State Debugging (context.write/read/miss + Memory Map dashboard
view); optional Rust hot-path optimizer (data-driven, triggered at >50M spans/week); SOC 2 Type II
preparation; air-gap hardening documentation; MCP registry listing.