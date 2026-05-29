# PulseTrace Medium Article Dossier

## Narrative Angle

**Working thesis:** multi-agent AI systems do not just need request tracing; they need behavior-aware observability. PulseTrace treats a production agent workflow as a graph of agents, handoffs, tool calls, costs, quality signals, shared-state events, and security risk, then keeps that analysis inside the operator's infrastructure by default.

**Audience:** engineers and AI platform builders operating LangGraph, AutoGen, CrewAI, OpenAI Agents SDK, MCP servers, or custom Python agent systems in production.

**Recommended title:** Building PulseTrace: Observability for Production Multi-Agent AI Systems

**Alternate titles:**

- Why Multi-Agent AI Needs Its Own Observability Layer
- Inside PulseTrace: Tracing, Evaluating, and Securing Agent Workflows
- What Traditional APM Misses About Agentic Systems

**Tone:** technical, concrete, and architecture-led. The article should explain design choices through real failure modes rather than read like a product launch announcement.

## One-Sentence Description

PulseTrace is a self-hosted, open-source observability platform for production multi-agent AI systems that captures OpenTelemetry-native spans, builds live agent graphs, detects loops and cascading failures, attributes cost per agent, evaluates quality locally first, and surfaces everything through a FastAPI control plane and React dashboard.

## Article Outline

### 1. Hook: Healthy Requests Can Hide Broken Agent Behavior

Open with a concrete failure:

> An agent workflow is returning HTTP 200s. Latency is acceptable. Error rate is low. But two agents are handing the same task back and forth, burning tokens every minute, while a downstream agent keeps using stale shared context.

Traditional APM can show that services are up. It usually cannot explain:

- Which agent handed off to which agent.
- Whether a graph topology has started cycling.
- Which output poisoned downstream agents.
- Which agent is responsible for a cost spike.
- Whether quality is semantically drifting over a session.
- Whether trace context survived MCP or A2A boundaries.
- Which agent wrote, read, or missed shared context keys.

### 2. What PulseTrace Is

Use the one-sentence description, then make the central contrast:

- Traditional APM observes services, requests, spans, and infrastructure.
- LLM observability tools often focus on prompts, completions, and evals.
- PulseTrace focuses on multi-agent execution as a live graph plus a quality, cost, and security surface.

### 3. The Seven Failure Modes

Use this table in the article.

| Failure mode | What goes wrong | PulseTrace mechanism |
| --- | --- | --- |
| Inter-agent opacity | You cannot see who said what to whom | SDK callbacks emit OTel spans with agent and operation attributes |
| Loops and deadlocks | Agents cycle or repeat equivalent outputs | DFS cycles, SHA-256 state hashes, embedding convergence |
| Cascading failures | A bad upstream output corrupts downstream work | Reverse graph traversal with BFS-style root-cause attribution |
| Cost overruns | Token spend is invisible by agent/session/model | Per-span token and model attributes plus pricing aggregation |
| Session degradation | Quality erodes gradually while request metrics stay green | CUSUM drift, isolation forest anomalies, embedding baselines |
| Protocol boundary opacity | Trace context disappears across MCP/A2A calls | W3C `traceparent` and PulseTrace context propagation |
| Shared state failures | Agents read stale, missing, or overwritten context | Context write/read/miss events and memory-map visualization |

### 4. Architecture Walkthrough: Span to Dashboard

Core flow:

```text
Python SDKs
  -> OTLP HTTP/gRPC collector
  -> Redis Streams
  -> Agent graph analyzer + evaluation engine
  -> TimescaleDB primary storage / optional ClickHouse analytics
  -> FastAPI REST + WebSocket API
  -> React dashboard
```

Explain the role of each stage:

- **SDKs:** run in the user's application and emit spans without modifying frameworks.
- **Collector:** absorbs OTLP traffic, parses protobuf or JSON, batches by trace, and publishes to Redis Streams.
- **Redis Streams:** decouples ingestion from graph analysis, evaluation, alerts, and live dashboard updates.
- **Analyzer:** builds in-memory graph state, detects cycles/stalls/cascades, writes graph snapshots and alerts.
- **Eval engine:** runs tiered quality and anomaly checks, escalating only when cheaper methods are inconclusive.
- **Storage:** TimescaleDB stores time-series traces and evaluations; ClickHouse is available for high-volume analytical reads.
- **API:** serves traces, agents, sessions, evaluations, billing, AISPM, alerts, and WebSocket streams.
- **Dashboard:** renders graph, timelines, alerts, cost attribution, session analytics, memory map, AISPM, latency, and Tier 4 usage.

Suggested diagram:

```mermaid
flowchart LR
  A["Agent App + PulseTrace SDK"] -->|OTLP HTTP/gRPC| B["Collector"]
  B -->|XADD| C["Redis Streams"]
  C --> D["Graph Analyzer"]
  C --> E["Eval Engine"]
  D --> F["TimescaleDB"]
  E --> F
  D --> C
  E --> C
  F --> G["FastAPI"]
  C --> G
  G -->|REST + WebSocket| H["React Dashboard"]
  F -. optional analytics .-> I["ClickHouse"]
```

### 5. Why Graph Analysis Matters

Multi-agent systems are graph-shaped. A flat trace timeline is useful, but it does not show topology.

Important points:

- The analyzer treats agents as nodes and interactions as edges.
- DFS cycle detection catches obvious loops such as `researcher -> reviewer -> researcher`.
- SHA-256 state hashing catches repeated state even when the call path changes.
- Reverse graph traversal helps identify the upstream agent that caused a downstream failure.
- A session finite-state machine turns raw events into a simpler health model.

Article phrasing:

> In a normal trace, a loop looks like a long list of successful spans. In an agent graph, it looks like a cycle.

### 6. Why Local-First Evaluation Matters

PulseTrace's evaluation story should be framed as "cheap and private first, expensive and external only when explicitly configured."

Tier summary:

| Tier | Methods | Default posture |
| --- | --- | --- |
| Tier 1 | Status/schema-style checks, token z-scores, isolation forest, SHA-256 stalls | Always-on deterministic checks |
| Tier 2 | Local sentence embeddings for drift and convergence | Enabled when `PULSETRACE_EVAL_TIER_MAX >= 2` |
| Tier 3 | Local NLI and fact-checking models | Opt-in heavier local model tier |
| Tier 4 | External LLM fallback | Opt-in only, gated by config and task whitelist |

Key claim to use carefully:

- Docs position the system around **60-80% local/deterministic evaluation**, avoiding LLM-as-judge for most spans.
- Phrase this as a design goal and documented positioning unless backed by a benchmark in the article.

Suggested sentence:

> The architectural bet is that most operational questions do not require an LLM judge. Error status, token anomalies, graph cycles, repeated state, and embedding convergence can be detected locally, quickly, and without sending production payloads out of the environment.

### 7. Cost Attribution as an Observability Primitive

Explain that agent systems can hide spend because a single workflow may use multiple models across multiple agents.

PulseTrace captures:

- `gen_ai.request.model`
- `gen_ai.usage.input_tokens`
- `gen_ai.usage.output_tokens`
- `pt.cost.usd`
- agent, session, trace, framework, and operation metadata

The API and dashboard can aggregate by:

- agent
- model
- session
- trace
- time window

The article should connect this to model-routing decisions: a costly agent with stable quality may be a candidate for a cheaper model, while a cheap but low-quality agent may be causing downstream cost through retries or cascades.

### 8. Operations, Privacy, and Deployment

Operational claims:

- Docker Compose is the primary deployment path.
- `docker compose --profile full -f infra/docker-compose.yml up` starts the full stack.
- Services include TimescaleDB, Redis, collector, analyzer, eval engine, API, and dashboard.
- Auth supports API keys and JWT/RBAC.
- WebSocket endpoints are mediated by the API rather than exposing Redis.
- Payload capture is off by default in the documented privacy model.
- Slim mode supports tracing-only or reduced-evaluation deployments.
- Air-gapped deployments are a design goal for local tiers; avoid claiming Tier 4 is air-gap compatible because Tier 4 is external by definition.

### 9. Advanced Layer: Security, RAG, and Scale

Frame these as advanced or optional capabilities:

- **AISPM:** computes agent risk from tool access, error patterns, cost, evaluation quality, handoffs, and blast radius.
- **eBPF sidecar:** optional Kubernetes-only privileged sidecar that captures kernel-level events such as process execution, file opens, network connections, and file descriptor cleanup, then correlates them with trace context.
- **RAG faithfulness:** evaluates retrieval-augmented generation with BM25, embedding similarity, claim grounding, and entity hallucination checks.
- **ClickHouse:** optional analytics backend for higher-volume deployments and a migration path from TimescaleDB.
- **Rust collector:** optional high-performance path if Go collector GC/throughput becomes a measured bottleneck.

### 10. Closing

Close on the broader lesson:

> Agent observability needs to understand behavior, not just requests. The useful unit is not only a span; it is the graph of spans, the state they read and write, the cost they accumulate, and the quality signals they produce over time.

## Key Facts and Proof Points

### Product Positioning

- Self-hosted and open source.
- Built for production multi-agent AI systems.
- Targets LangGraph, AutoGen, CrewAI, OpenAI Agents SDK, MCP server tracing, and custom agents.
- Uses OpenTelemetry-native span export.
- Designed to avoid data egress by default for core evaluation tiers.

Primary sources:

- `README.md`
- `Docs/codebase-explained/01-overview.md`
- `Docs/codebase-explained/04-features.md`

### Stack

- Python 3.11+ for SDKs, API, analyzer, evaluation engine, storage adapters, AISPM, and agent tests.
- Go for the primary collector.
- Rust for optional collector experimentation/high-performance path.
- TypeScript/React/Vite for the dashboard.
- C/eBPF and Go userspace components for the optional kernel sidecar.
- Redis Streams for message bus and Redis keys for graph/session state.
- TimescaleDB as the primary time-series store.
- ClickHouse as an optional analytical store.
- FastAPI for the control plane.

Primary sources:

- `Docs/codebase-explained/02-tech-stack.md`
- `Docs/codebase-explained/03-architecture.md`
- `Docs/codebase-explained/09-infrastructure.md`

### Implemented Code Anchors

Use these as "where this lives" references in the article or appendix.

| Area | Source anchor | What it proves |
| --- | --- | --- |
| SDK export | `sdks/pulsetrace-core/src/pulsetrace_core/exporter.py` | OTLP HTTP export, batch queue, retries, queue overflow behavior |
| Core models | `sdks/pulsetrace-core/src/pulsetrace_core/models.py` | Span and evaluation data shape |
| Trace context | `sdks/pulsetrace-core/src/pulsetrace_core/context.py` | W3C-style trace context helpers |
| Graph analyzer | `analyzer/graph.py` | DFS/BFS/SHA-256/FSM integration in span processing |
| Graph algorithms | `analyzer/algorithms/` | Cycle detection, cascade attribution, state hashing, FSM |
| Eval orchestration | `eval/pipeline.py` | Tier gating, local evaluators, RAG path, Tier 4 gating |
| API app | `api/main.py` | Middleware, routers, WebSocket registration |
| Dashboard tabs | `dashboard/src/App.tsx` | Concrete UI views exposed in the SPA |
| Storage | `storage/dual_writer.py`, `storage/clickhouse_adapter.py` | TimescaleDB/ClickHouse migration path |
| AISPM | `aispm/aispm/` | Risk scoring, policy engine, blast-radius estimation |
| eBPF | `ebpf/bpf/trace_agent.bpf.c`, `ebpf/correlator/correlator.go` | Kernel event capture and PID trace correlation |

### Dashboard Views

Current dashboard tabs from `dashboard/src/App.tsx`:

- Agent Graph
- Trace Timeline
- Trace Explorer
- Latency
- Failure Analysis
- Loop Alerts
- Cost Attribution
- Session Analytics
- Tier 4 Usage
- Memory Map
- Security (AISPM)

### API Surface

API server routers registered in `api/main.py`:

- billing
- AISPM
- circuit breakers
- context events
- evaluations
- health
- analytics
- traces
- agents
- sessions
- alerts
- audit
- internal KPI
- WebSocket handlers

## Suggested Code Snippets

### Quickstart Snippet

Use a shortened version of the README LangGraph example:

```python
from pulsetrace_langgraph import LangGraphTracer
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode

tracer = LangGraphTracer(
    exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"),
)

def researcher_node(state):
    ctx = TraceContext()
    agent = AgentNode(
        agent_id="researcher",
        agent_name="Researcher",
        agent_role="research",
        framework="langgraph",
    )
    tracer.on_agent_start(ctx, agent)
    # agent logic
    tracer.on_agent_end(ctx, agent)
    return state
```

Use this to show the integration model, not as a complete tutorial.

### Deployment Snippet

```bash
docker compose --profile full -f infra/docker-compose.yml up
```

Then mention:

- Dashboard: `http://localhost:3000`
- API docs: `http://localhost:8000/api/docs`
- OTLP HTTP collector: `http://localhost:4318`
- OTLP gRPC collector: `localhost:4317`

## Suggested Visuals

1. **Architecture diagram:** SDKs to collector to Redis to analyzer/eval to storage/API/dashboard.
2. **Agent loop diagram:** Agent A -> Agent B -> Agent C -> Agent A, annotated with DFS cycle detection.
3. **Tiered evaluation ladder:** Tier 1 deterministic, Tier 2 embeddings, Tier 3 local NLI, Tier 4 external fallback.
4. **Memory map mock:** agents as rows, context keys as columns, cells showing write/read/miss.
5. **Cost attribution mock:** per-agent bar or pie chart showing spend concentration.

## Glossary Notes

- **Agent graph:** Directed graph where nodes are agents and edges are handoffs, tool calls, messages, or framework boundary interactions.
- **OTLP:** OpenTelemetry Protocol, used to send spans from SDKs to the collector.
- **Redis Streams:** Append-only Redis stream structure used as PulseTrace's internal message bus.
- **TimescaleDB hypertable:** PostgreSQL/TimescaleDB table partitioned for time-series workloads.
- **CUSUM:** Statistical method for detecting changes in a time series mean.
- **Isolation forest:** Anomaly detection model for identifying unusual multivariate points.
- **MCP:** Model Context Protocol, an emerging protocol for tool/server integration.
- **A2A:** Agent-to-Agent communication/protocol boundary.
- **AISPM:** AI Security Posture Management.
- **eBPF:** Linux kernel technology for low-overhead event tracing.
- **RAG faithfulness:** Whether generated claims are grounded in retrieved source material.

## Claims to Avoid or Qualify

- Do not say `ARCHITECTURE.md` is the current source of truth without qualification; it labels itself as a pre-implementation specification. Prefer `Docs/codebase-explained/` and source files for current implementation shape.
- Do not say every advanced capability is enabled by default. eBPF, ClickHouse, Tier 3, Tier 4, Rust collector, and some security/deployment paths are optional or profile-gated.
- Do not imply Tier 4 is private or air-gapped. Tier 4 is external LLM fallback and should be described as opt-in.
- Do not claim benchmarked throughput unless citing actual load-test results. The collector documentation states targets such as 10,000 spans/second and sub-5ms P99 from receive to Redis publish.
- Do not claim zero span loss. The SDK batch exporter intentionally drops old spans on queue overflow to avoid blocking the user's agent process.
- Do not claim payloads are always captured. Payload capture is configurable and off by default in the privacy model.
- Do not overstate "60-80% cost reduction" as measured production data unless a benchmark is included. Safer phrasing: "the architecture is designed so 60-80% of evaluations can run locally or deterministically."

## Medium Article Draft Skeleton

```markdown
# Building PulseTrace: Observability for Production Multi-Agent AI Systems

An agent workflow can be broken while every HTTP request still looks healthy...

## The Failure Modes Traditional APM Misses

[Use the seven failure modes table.]

## PulseTrace in One Diagram

[Insert architecture diagram.]

## Instrumentation: Make Agent Behavior Visible

[Explain SDKs, OTel spans, callback-only instrumentation, framework support.]

## From Spans to Graphs

[Explain collector, Redis Streams, analyzer, DFS/BFS/SHA-256/FSM.]

## Evaluating Quality Without Calling an LLM by Default

[Explain tiered evaluation and local-first posture.]

## Cost Is a First-Class Signal

[Explain token/model capture, cost aggregation, routing recommendations.]

## Operating It Yourself

[Explain Docker Compose, auth, RBAC, WebSockets, privacy, slim mode.]

## Beyond Observability: Security and Scale

[Explain AISPM, eBPF, RAG faithfulness, ClickHouse, Rust collector as optional/advanced.]

## What This Architecture Taught Me

[Lessons: graph-shaped systems need graph-shaped observability; cheap checks first; tracing should never break the observed app; self-hosting changes design constraints.]

## Closing

Agent observability needs to understand behavior, not just requests.
```

## Builder Lessons to Include

- Use standards at the boundary: OTLP lets PulseTrace interoperate instead of inventing a new ingestion protocol.
- Keep instrumentation non-invasive: SDK hooks should never break the app being observed.
- Decouple hot-path ingest from expensive analysis: Redis Streams let collector, analyzer, eval, and dashboard evolve independently.
- Evaluate cheap signals first: deterministic and local-model checks handle many operational failures without external LLM calls.
- Treat cost as telemetry, not finance afterthought: token and model metadata should travel with spans.
- Store operational history in a time-series database, but keep live graph state close to the stream.
- Make privacy a default posture: capture metadata by default, payloads only when configured.

## Source Index

- Product overview: `README.md`, `Docs/codebase-explained/01-overview.md`
- Tech stack: `Docs/codebase-explained/02-tech-stack.md`
- Architecture: `Docs/codebase-explained/03-architecture.md`
- Features: `Docs/codebase-explained/04-features.md`
- Data flows: `Docs/codebase-explained/05-data-flows.md`
- Design decisions: `Docs/codebase-explained/06-design-patterns.md`
- SDKs: `Docs/codebase-explained/07-modules/sdks.md`
- Collector: `Docs/codebase-explained/07-modules/collector.md`
- Analyzer: `Docs/codebase-explained/07-modules/analyzer.md`
- Eval engine: `Docs/codebase-explained/07-modules/eval-engine.md`
- API server: `Docs/codebase-explained/07-modules/api-server.md`
- Dashboard: `Docs/codebase-explained/07-modules/dashboard.md`
- Storage: `Docs/codebase-explained/07-modules/storage.md`
- AISPM/eBPF: `Docs/codebase-explained/07-modules/ebpf-aispm.md`
- Cross-cutting concerns: `Docs/codebase-explained/08-cross-cutting.md`
- Infrastructure: `Docs/codebase-explained/09-infrastructure.md`
- Development guide: `Docs/codebase-explained/10-development-guide.md`
- Glossary: `Docs/codebase-explained/11-glossary.md`
