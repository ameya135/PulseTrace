# PulseTrace — Task Tracker

> Aligned with Launch Plan v4.0 · March 2026
> Phases: 0 (pre-code) → 1 (Months 1–5) → 2 (Months 5–10) → 3 (Months 10–16)

Legend: `[ ]` pending · `[x]` done · `[~]` in progress · `[!]` blocked

---

## Phase 0 — Foundation (Pre-Code)

> All Phase 0 tasks must complete before any public-facing code or content is published.

### 0.1 Naming & Brand Resolution [DO NOT DO THIS ENTIRE POINT 0.1, USER WILL TAKE CARE OF IT]

- **[CRITICAL]** Research 5+ brand name candidates and check domain availability
  - Candidates: PulseTrace, FlowLens, Meridian, Conduit, Tracepath + 2 from discovery vocab
  - Check: `.com`, `.dev`, `.io` TLD availability for each
  - Check: PyPI package name availability for `{name}-core`, `{name}-langgraph`, etc.
  - Check: npm package name availability for dashboard package
  - Check: GitHub org name availability
  - Check: trademark conflicts (especially existing AI/observability tools)
  - *Note: "PulseTrace" conflicts with Alibaba AgentScope branding — treat as placeholder only*
- Select final brand name with domain registered
- Register chosen domain(s)
- Create GitHub organization under final name
- Reserve PyPI namespace (publish empty placeholder packages if needed)
- Reserve npm namespace
- Create Twitter/X handle
- Register on Hacker News if not already done

### 0.2 Development Environment

- Set up local dev environment: Python 3.11+, Go 1.22+, Node 20+, Docker Desktop
- Install TimescaleDB locally for schema development
- Install Redis locally for stream development
- Configure pre-commit hooks: `ruff`, `mypy`, `golangci-lint`
- Set up GitHub repository with branch protection on `main`
- Create initial project structure:
  ```
  /
  ├── sdks/          (Python SDK packages)
  ├── collector/     (Go span collector)
  ├── analyzer/      (Python graph analyzer)
  ├── eval/          (Python evaluation engine)
  ├── api/           (FastAPI server)
  ├── dashboard/     (React TypeScript app)
  ├── infra/         (Docker Compose, Dockerfiles)
  ├── Docs/          (existing launch plan)
  ├── ARCHITECTURE.md
  └── TODO.md
  ```
- Create `CONTRIBUTING.md` with development setup instructions
- Create MIT `LICENSE` file
- Create initial `README.md` with product description and "star us on GitHub" CTA
- Set up GitHub Actions CI skeleton (lint + test jobs, no deploy yet)

### 0.3 Technical Spike — LangGraph Callback Depth

> Time-box: 2 days · Resolves Open Question T-1

- Install LangGraph latest in a throwaway environment
- Instrument a 3-agent LangGraph workflow using every available callback hook
- Document: which events are observable (node start/end, state transitions, handoffs, tool calls)
- Document: which events are NOT observable without graph modification
- Document: async vs. sync callback behavior
- Document: streaming token callback availability
- Determine: can parent span context be propagated through LangGraph state? How?
- Write findings in `Docs/spikes/langgraph-callback-depth.md`
- Update `pulsetrace-langgraph` hook design based on findings

### 0.4 Technical Spike — OTel GenAI SIG Attribute Schema

> Time-box: 1 day · Resolves risk T-2

- Review current OTel GenAI SIG semantic conventions ([https://opentelemetry.io/docs/specs/semconv/gen-ai/](https://opentelemetry.io/docs/specs/semconv/gen-ai/))
- Map PulseTrace `Span` model attributes to OTel GenAI SIG attribute names
- Identify any PulseTrace-specific attributes that need custom namespace (`pt.*`)
- Design adapter layer that translates OTel GenAI SIG → PulseTrace internal schema
- Document mapping in `Docs/spikes/otel-attribute-mapping.md`
- Subscribe to OTel GenAI SIG mailing list / GitHub issues for change notifications

### 0.5 Technical Spike — Local Eval Model Benchmarking

> Time-box: 3 days · Resolves Open Questions E-1 and E-2 · Produces first public credibility artifact

- Download and run `all-MiniLM-L6-v2` locally via `sentence-transformers`
- Download and run `all-mpnet-base-v2` locally via `sentence-transformers`
- Download and run `DeBERTa-v3-base` locally via `transformers`
- Download and run `MiniCheck-Flan-T5-Large` locally via `transformers`
- Construct 25 test pairs for each evaluation task:
  - Loop convergence detection (semantically similar but non-identical agent outputs)
  - Cascading failure attribution (expected vs. degraded outputs across agent chain)
  - Faithfulness checking (claim-document grounding, synthetic RAG examples)
- Record accuracy and inference time for each model on development hardware
- Test Q4_K_M GGUF quantization vs. full precision: accuracy delta acceptable?
- Determine: does any model need Q5_K_M or Q6_K for acceptable quality?
- Note: DeBERTa-v3-base target latency is 20–40ms (not <10ms as previously stated); MiniCheck-Flan-T5-Large ~80ms/claim
- Confirm bespoke-minicheck-7B requires GPU — document as optional upgrade only, not default bundle
- Document results in `Docs/spikes/eval-model-benchmarks.md`
- **Publish results as a public GitHub Gist** (first technical credibility artifact)
- Verify Apache 2.0 license for all four bundled models before proceeding

### 0.6 Core Data Model Design

- Finalize all Pydantic v2 data models (reference: `ARCHITECTURE.md §4`)
  - `Span` — confirm all fields with OTel SIG mapping from spike 0.4
  - `AgentEvent` — confirm event type enumeration
  - `WorkflowTrace` — confirm aggregation fields
  - `EvaluationResult` — confirm `evaluation_type` enumeration covers all failure modes
  - Verify `tier_used` field supports `Literal[1, 2, 3, 4]` for Tier 4 LLM fallback
  - `AgentGraph`, `AgentNode`, `AgentEdge`
  - `CircuitBreakerRule` — Phase 2 but design now to avoid schema breaks
- Write unit tests for all models (validation, serialization, deserialization)
- Finalize TimescaleDB DDL (reference: `ARCHITECTURE.md §5.1`)
- Finalize Redis key schema (reference: `ARCHITECTURE.md §5.2`)
- Create `pulsetrace-core/models.py` with finalized models
- Publish models to internal dev environment for SDK authors to reference

---

## Phase 1 — Core Product (Months 1–5)

> Goal: OSS multi-agent trace collector with Tier 1+2 LLM-free eval engine and self-hosted dashboard.

### 1.1 SDK — pulsetrace-core

- Create Python package scaffold (`pyproject.toml`, `src/pulsetrace_core/`)
- Implement `Tracer` context manager: start/end span, set attributes
- Implement OTel OTLP exporter (gRPC + HTTP)
- Implement `TraceContext` propagation (W3C `traceparent` header injection)
- Implement async-safe span queue with configurable flush interval
- Implement `PULSETRACE_CAPTURE_PAYLOADS` payload capture toggle
- Implement `PULSETRACE_REDACT_PAYLOADS` redaction at export time
- Design and implement `SpanEmitter` plugin protocol (Python Protocol class)
- Document plugin interface in `Docs/plugin-interface.md` — semver-stable from Day 1
- Write unit tests (>80% coverage)
- Write integration test against local collector
- Write `README.md` with quickstart example
- Publish to PyPI (`pulsetrace-core`)
- Set up GitHub Actions publish workflow (on tag)

### 1.2 SDK — pulsetrace-langgraph

- Create Python package scaffold (depends on `pulsetrace-core`)
- Implement node callback hooks (start/end): wrap `add_node` in `StateGraph`
- Implement state transition event capture
- Implement handoff edge tracing between nodes
- Implement tool call capture within nodes
- Implement LLM call span capture (token counts, model, cost)
- Implement async graph support (`AsyncStateGraph`)
- Implement as `SpanEmitter` plugin (not special-cased core code)
- Write unit tests with mocked LangGraph workflow
- Write end-to-end test with real 3-node LangGraph
- Write `README.md` with one-line setup example
- Publish to PyPI (`pulsetrace-langgraph`)

### 1.3 SDK — pulsetrace-autogen

- Create Python package scaffold (depends on `pulsetrace-core`)
- Implement `ConversableAgent` reply hook wrapper
- Implement `GroupChat` message routing tracing
- Implement `UserProxyAgent` tool execution capture
- Implement LLM call span capture (model, tokens, cost)
- Implement as `SpanEmitter` plugin (not special-cased core code)
- Write unit tests with mocked AutoGen workflow
- Write end-to-end test with real 2-agent AutoGen conversation
- Write `README.md` with one-line setup example
- Publish to PyPI (`pulsetrace-autogen`)

### 1.4 SDK — pulsetrace-crewai

- Create Python package scaffold (depends on `pulsetrace-core`)
- Implement `Task` lifecycle hooks (start, complete, fail)
- Implement `Crew` kickoff and completion hooks
- Implement `Agent.execute_task` tracing with role attribution
- Implement tool call capture within CrewAI agents
- Implement as `SpanEmitter` plugin (not special-cased core code)
- Write unit tests with mocked CrewAI workflow
- Write end-to-end test with real 2-agent Crew
- Write `README.md` with one-line setup example
- Publish to PyPI (`pulsetrace-crewai`)

### 1.4b SDK — pulsetrace-openai-agents

- Create Python package scaffold (depends on `pulsetrace-core`)
- Implement `Runner` lifecycle hooks (start, step, complete)
- Implement `Agent` handoff and tool call capture
- Implement LLM call span capture (model, tokens, cost)
- Implement as `SpanEmitter` plugin (not special-cased core code)
- Write unit tests with mocked OpenAI Agents SDK workflow
- Write end-to-end test with real 2-agent workflow
- Write `README.md` with one-line setup example
- Publish to PyPI (`pulsetrace-openai-agents`)

### 1.5 Span Collector — Python Placeholder

> Replaces the Go collector until Month 3. Same OTLP interface, lower throughput.

- Implement Python OTLP gRPC receiver (`:4317`)
- Implement Python OTLP HTTP receiver (`:4318`)
- Implement span validation (drop malformed spans with structured error log)
- Implement batching: publish to Redis Stream (`pt:stream:spans`) in 100ms windows
- Expose `/health` endpoint
- Expose `/metrics` Prometheus endpoint (spans_received_total, spans_dropped_total)
- Containerize with Dockerfile
- Add to Docker Compose (`collector` service)

### 1.6 Span Collector — Go Implementation

> Replaces Python placeholder in Month 3–5. Same external interface, no API changes.
> Rust hot-path rewrite deferred to Phase 3 if >50M spans/week performance demand materializes.

- Initialize Go project with Go modules (`collector/`)
- Add dependencies: Go OTel SDK, protobuf, Redis client, Prometheus client
- Implement OTLP gRPC receiver (`:4317`)
- Implement OTLP HTTP/JSON receiver (`:4318`)
- Implement goroutine-based concurrent span processing pipeline
  - `sync.Pool` for span allocation recycling (mitigates GC pauses)
  - Worker pool pattern for Redis publish goroutines
- Implement protobuf serialization for Redis publish
- Implement configurable batching window (`PULSETRACE_BATCH_WINDOW_MS`)
- Implement Redis Stream publish with backpressure (block on full stream)
- Implement `SpanProcessor` plugin interface
- Implement `/health` endpoint
- Implement `/metrics` Prometheus endpoint
- Write unit tests (span validation, batching logic, plugin interface)
- Write load test: target 10,000 spans/sec, P99 <5ms
- Monitor P99 latency under load; document GC pause behavior
- Replace Python collector in Docker Compose
- Update CI to build Go binary

### 1.7 Agent Graph Analyzer

- Set up Python service scaffold (`analyzer/`)
- Implement Redis Stream consumer (`pt:stream:spans`)
- Implement in-memory graph builder (agent nodes + directed edges)
- Implement DFS cycle detection on each new handoff edge
  - Cycle path extraction (list of agent_id sequences)
  - Publish loop alert to `pt:stream:alerts` on cycle detected
- Implement SHA-256 state hash computation per span
  - Hash: `(agent_id, operation_type, output_payload_hash)`
  - Detect hash collision (semantic stall) → publish alert
- Implement BFS cascading failure attribution
  - On error span: traverse incoming edges to find root cause chain
  - Write `EvaluationResult` with `evaluation_type=cascading_failure`
- Implement session FSM for session-level pattern tracking
  - States: `active`, `degrading`, `stalled`, `recovering`, `terminated`
  - CUSUM-based state transition triggers
- Implement `AgentGraph` snapshot writer → TimescaleDB `agent_graphs` table
- Implement `WorkflowTrace` aggregator → TimescaleDB `workflow_traces` table
- Write unit tests for each algorithm
- Write integration test with Redis + TimescaleDB
- Containerize with Dockerfile

### 1.8 Local Evaluation Engine — Tier 1

- Set up Python service scaffold (`eval/`)
- Implement Redis Stream consumer (`pt:stream:spans`)
- Implement Tier 1 evaluators:
  - **Schema validator:** Pydantic model validation on `input_payload` / `output_payload`
  - **Token count Z-score:** rolling per-agent Z-score, alert if |Z| > 3.0
  - **CUSUM change detector:** detect sustained drift in token counts per agent
  - **SHA-256 stall detector:** detect repeated state hash (shared with Analyzer)
  - **Isolation forest:** fit on session feature vectors; score each new trace
- Implement `EvaluationResult` writer → TimescaleDB and `pt:stream:eval_results`
- Write unit tests for each evaluator
- Write integration test end-to-end with span fixtures

### 1.9 Local Evaluation Engine — Tier 2

- Add `sentence-transformers` dependency
- Implement model loader with warm-up at service start
  - Load `all-MiniLM-L6-v2` (22MB) always
  - Load `all-mpnet-base-v2` (420MB) if `PULSETRACE_EVAL_TIER_MAX >= 2` and env permits
- Implement loop convergence detector (cosine similarity on output embeddings)
  - Buffer last N outputs per agent in Redis (`pt:session:{id}:embeddings`)
  - Alert if cosine similarity > 0.95 for 3 consecutive outputs
- Implement output drift detector (mpnet-based embedding drift over session)
- Implement Tier 2 → Tier 1 fallback logic (only invoke Tier 2 when Tier 1 inconclusive)
- Implement model inference time monitoring (log if latency exceeds SLO)
- Add `PULSETRACE_EVAL_TIER_MAX=1` guard (skip Tier 2 if set)
- Write unit tests with synthetic embedding pairs
- Write load test: target <15ms P99 per pair on 4-core CPU

### 1.9b Local Evaluation Engine — Tier 4 LLM Fallback (opt-in)

> Ships as Phase 2 feature but infrastructure scaffolding in Phase 1 for opt-in testing.

- Add `PULSETRACE_EVAL_LLM_FALLBACK_KEY` env var support (empty = disabled)
- Implement LLM fallback dispatcher: routes to user-configured provider (OpenAI, Anthropic)
- Implement fallback task whitelist: `open_ended_quality`, `rubric_scoring`, `mathematical_facts`
- Add clear documentation: which tasks "benefit" from LLM fallback and why
- Ensure `llm_call_made: bool` field in `EvaluationResult` is correctly set to `True` for Tier 4
- Write integration test: Tier 4 only fires when explicitly enabled
- Add `PULSETRACE_EVAL_TIER_MAX=4` guard

### 1.10 Storage Backend

- Write `docker-compose.yml` `timescaledb` service definition
  - Image: `timescale/timescaledb:latest-pg16`
  - Volume: named `pgdata`
  - Health check: `pg_isready`
- Write `docker-compose.yml` `redis` service definition
  - Image: `redis:7-alpine`
  - Volume: named `redisdata`
  - Health check: `redis-cli ping`
- Write database initialization SQL scripts (reference: `ARCHITECTURE.md §5.1`)
  - All `CREATE TABLE` statements
  - All `create_hypertable` calls
  - All indexes
  - Retention policy setup (`add_retention_policy`)
- Implement async SQLAlchemy connection pool (used by Analyzer, Eval Engine, API)
- Implement Redis async client wrapper (used by Collector, Analyzer, Eval Engine)
- Write `db/migrations/` directory with versioned schema files

### 1.11 FastAPI Server

- Set up FastAPI project scaffold (`api/`)
- Implement all REST endpoints (reference: `ARCHITECTURE.md §6.1`)
  - `GET /api/v1/health` and `GET /api/v1/status`
  - Trace endpoints: list, get, spans, graph, evaluations
  - `POST /api/v1/ingest/spans` (HTTP SDK fallback)
  - Session endpoints: list, get, traces
  - Agent endpoints: list, history
  - Evaluation endpoints: list, summary
  - Alert endpoints: list
- Implement WebSocket endpoints (reference: `ARCHITECTURE.md §6.2`)
  - `WS /ws/traces` — bridge from `pt:stream:spans`
  - `WS /ws/graph/{session_id}` — bridge from Redis graph key
  - `WS /ws/alerts` — bridge from `pt:stream:alerts`
  - `WS /ws/evaluations` — bridge from `pt:stream:eval_results`
- Implement optional API key authentication middleware
- Implement request/response logging middleware
- Serve React SPA static build from `/` path
- Write integration tests for all REST endpoints
- Write WebSocket integration tests
- Containerize with Dockerfile

### 1.12 React + TypeScript Dashboard

- Initialize React project with Vite + TypeScript
- Install dependencies: `react-query`, `zustand`, `d3` (or `react-flow`), `recharts`, `tailwindcss`
- Implement API client with typed request/response models
- Implement WebSocket client with reconnection logic
- **View 1: Agent Graph**
  - Force-directed graph layout using `react-flow` or `d3-force`
  - Node annotations: cost (USD), evaluation score badge, status color
  - Edge labels: handoff count, edge type icon
  - Live update via `WS /ws/graph/{session_id}`
  - Click node → drawer with agent detail (spans, cost breakdown, eval history)
- **View 2: Trace Timeline**
  - Gantt-style span visualization (parent/child nesting)
  - Color-coded by operation type
  - Hover → span detail (tokens, cost, model, payload preview)
  - Filter by agent, status, time range
- **View 3: Failure Analysis**
  - Cascading failure attribution tree view
  - Root cause agent highlighted
  - Timeline of failure propagation with evaluation scores annotated
- **View 4: Loop Alerts**
  - Live alert feed via `WS /ws/alerts`
  - Alert cards: severity badge, loop type (topological / stall / convergence), agent path
  - Alert history table with filter/sort
  - "LLM-Free Savings" counter widget (estimated cost vs. LLM-as-judge)
- **View 5: Cost Attribution**
  - Per-agent cost breakdown (pie chart + table)
  - Per-model cost breakdown
  - Cost trend over time (line chart)
  - Cost anomaly highlights (Z-score > 3.0)
- **View 6: Session Analytics**
  - Session-level Z-score and CUSUM trend charts
  - Agent output quality over time (embedding drift score)
  - Session state FSM visualization (active / degrading / stalled)
- Implement responsive layout (desktop-first)
- Implement plugin Component Registry system
- Implement plugin slot system: `agent.detail.sidebar`, `trace.timeline.annotation`, `graph.node.overlay`, `dashboard.tab`
- Register all first-party views as plugins against this registry (no special-casing)
- Document plugin registry API in `Docs/plugin-interface.md`
- Write component unit tests (Vitest)
- Containerize with Dockerfile (nginx serve static build)

### 1.13 Docker Compose Deployment

- Write `docker-compose.yml` with all core services:
  - `timescaledb`, `redis`, `collector`, `analyzer`, `eval-engine`, `api`, `dashboard`
  - Health checks and `depends_on` with condition `service_healthy`
  - Named volumes for persistence
  - `pulsetrace` bridge network
- Write `docker-compose.override.yml` for local development (volume mounts, debug ports)
- Create `.env.example` with all environment variables and descriptions
- Implement `--profile tier3` for Tier 3 NLI eval container (opt-in, Phase 2)
- Implement `--profile slim` for tracing-only mode (no model containers)
- Write `Makefile` with convenience targets: `make up`, `make down`, `make logs`, `make test`
- Test: `docker compose up` starts all services on a clean machine in <5 minutes
- Test: single-command teardown and data persistence across restart

### 1.14 MCP Client-Side Tracing

- Add W3C TraceContext (`traceparent`) header injection to `pulsetrace-core` HTTP client helper
- Implement `MCPSpan` operation type in SDK: captures tool request schema, invocation metadata
- Validate MCP request payload against server capability manifest (JSON Schema) — Tier 1 eval
- Emit `mcp_compliance` `EvaluationResult` on schema violation
- Write integration test with a mock MCP server

### 1.15 Documentation

- Write `README.md` for monorepo root:
  - What is PulseTrace (30-word elevator pitch)
  - Quick demo GIF or screenshot
  - Docker Compose quickstart (3 commands)
  - SDK quickstart for LangGraph (one code block)
  - Links to full documentation
- Write SDK quickstart guides (one per framework)
- Write API reference (auto-generated from FastAPI OpenAPI schema)
- Write architecture overview (link to `ARCHITECTURE.md`)
- Write deployment guide (Docker Compose + environment variables)
- Publish documentation site (GitHub Pages or Mintlify)

### 1.16 Content Marketing — Phase 1

> Content cadence: 2+ pieces/week; minimum 20 pieces in first 10 weeks.

- Write **"How We Evaluate 1 Million Agent Traces for $0"**
  - Math section: $10K–$50K competitor cost vs. $0 PulseTrace cost
  - Technical architecture section: three-tier local eval engine
  - Quality benchmarks section: within 3–8% of GPT-4 on specific tasks
  - Target: Hacker News front page
  - Publish timing: Week 7–8, alongside or just before first SDK release
- Write **"The Hidden Cost of LLM-as-Judge in Production Observability"**
  - Cost compounding at scale
  - Sampling trade-offs and what gets missed
  - Privacy risk: data egress to third-party LLM APIs
  - Case for local evaluation
  - Target: MLOps Community Slack, LinkedIn, AI infrastructure discussions
- Write **"Why eBPF Cannot Debug Multi-Agent Failures"**
  - What eBPF can and cannot see at the kernel level
  - What semantic agent failures look like from above
  - Target: Week 11–13, as competitive positioning piece
- Submit first Show HN post (lead with LLM-free eval + loop detection)
- Post launch announcement to LangChain Discord, AutoGen GitHub, CrewAI Discord
- Write **'LangGraph Observability in 5 Minutes'** (tutorial + code) — Week 7, LangChain Discord, YouTube
- Write **'What Gets Lost at MCP Boundaries'** — Week 10, MCP community, LinkedIn
- Write **'When Agent B Doesn't Know What Agent A Said'** — Week 12, HN, Reddit r/MachineLearning
- Publish weekly changelogs, benchmark updates, community spotlights — ongoing
- Maintain daily presence in LangChain Discord, CrewAI Discord, AutoGen GitHub, MCP community channels — answer debugging questions BEFORE PulseTrace launch to build domain reputation

---

## Phase 2 — Advanced Features (Months 5–10)

> Goal: MCP/A2A full tracing, Circuit Breaker API, Tier 3 NLI eval, Pro Cloud launch. (Months 5–10)

### 2.1 Full MCP/A2A Cross-Boundary Tracing

- Implement MCP server instrumentation library
  - Extract `traceparent` from inbound MCP request headers
  - Execute tool as child span with full trace context
  - Emit capability validation span (JSON Schema check)
  - Emit execution outcome span (success/error + response schema)
- Implement A2A delegation tracing
  - Cross-framework trace context propagation via A2A protocol
  - Unified agent graph rendering across framework boundaries
- Publish MCP server instrumentation as separate package (`pulsetrace-mcp-server`)
- Update dashboard Agent Graph view to render cross-framework traces
- Write **"What Gets Lost at MCP Boundaries"** content piece

### 2.2 Enhanced Cost Attribution

- Implement multi-provider model pricing table (OpenAI, Anthropic, Google, Mistral, etc.)
- Implement per-step cost attribution (not just per-trace)
- Implement cost anomaly detection: statistical Z-score + CUSUM per agent per model
- Implement budget governance:
  - Per-workflow cost threshold configuration
  - Alert channels: Slack, email, webhook
  - `cost_overrun` circuit breaker trigger integration
- Implement routing recommendation engine:
  - Per-agent quality/cost signals from Tier 2+3 eval engine
  - Suggest lower-cost model when quality signal is within acceptable range
- Implement pre-execution cost prediction: historical trajectory clustering + goal embedding similarity

### 2.3 Circuit Breaker API

- Implement `CircuitBreakerRule` CRUD API endpoints (reference: `ARCHITECTURE.md §6.1`)
- Implement circuit breaker evaluation engine (subscribes to `pt:stream:alerts` + `pt:stream:eval_results`)
- Implement trigger types:
  - `loop` — any loop detection alert
  - `cost_overrun` — cost exceeds budget threshold
  - `stall` — agent produces no output for N seconds
  - `error_rate` — error rate exceeds threshold over sliding window
  - `quality_threshold` — eval score drops below threshold for N consecutive outputs
- Implement actions:
  - `halt` — publish halt event to `pt:stream:alerts` (SDK polls + respects)
  - `pause_and_alert` — send alert without halting execution
  - `reroute` — publish reroute event with fallback graph ID
- Implement alert dispatchers: Slack webhook, email (SMTP), generic HTTP webhook
- Add circuit breaker rule management UI to dashboard
- Write integration tests: quality-based trigger end-to-end

### 2.4 Evaluation Engine — Tier 3

- Add Tier 3 container (`eval-engine-tier3`) to Docker Compose `--profile tier3`
- Implement model loader for `DeBERTa-v3-base` (185MB)
- Implement model loader for `MiniCheck-Flan-T5-Large` (350MB)
- Implement entailment evaluator (DeBERTa-v3-base):
  - "Does this output follow from this context?" — for cascading failure attribution
  - Label: entailment / neutral / contradiction + confidence score
- Implement faithfulness evaluator (MiniCheck-Flan-T5-Large):
  - Claim-level grounding verification (placeholder until Phase 3 RAG pipeline)
- Implement Tier 3 → Tier 2 fallback: only invoke when Tier 2 is inconclusive and `PULSETRACE_EVAL_TIER_MAX=3`
- Enable quality-based circuit breaking (faithfulness score → circuit breaker trigger)
- Write load test: <120ms P99 per pair on 4-core CPU

### 2.5 Billing & Pro Cloud

- Design Pro Cloud architecture (managed TimescaleDB + Redis + PulseTrace services)
- Implement user account system and workspace isolation
- Integrate billing provider (Stripe)
- Implement usage metering: WAI count, eval count, retention period
- Define Pro Cloud pricing tiers ($99/$149/$299/month)
- Launch Pro Cloud waitlist → onboard first paying teams

### 2.6 Tier 4 LLM Fallback — Full Phase 2 Release

> Full release of infrastructure scaffolded in Phase 1 (§1.9b).

- Finalize whitelist of tasks benefiting from LLM fallback
- Ship Tier 4 documentation page with benchmarks showing where local models fall short
- Add cost tracking for Tier 4 LLM API calls (separate from agent cost attribution)
- Add Tier 4 usage dashboard widget (calls/day, cost/day, accuracy comparison vs Tier 3)

---

## Phase 3 — Enterprise/RAG (Months 10–16)

> Goal: RAG quality monitoring, AISPM, eBPF sidecar, enterprise compliance. (Months 10–16)

### 3.0 ClickHouse Cloud Migration

- Implement dual-write adapter: spans written simultaneously to TimescaleDB + ClickHouse Cloud
- Run performance comparison at scale; validate query latency improvement
- Implement zero-downtime migration script
- Switch reads to ClickHouse after validation period
- Deprecate TimescaleDB path (retain as self-hosted option)
- Update Docker Compose to include ClickHouse Cloud connector profile

### 3.1 RAG Faithfulness Pipeline

- Implement BM25 retrieval relevance scorer (BM25Okapi via `rank-bm25`)
  - Score: retrieved chunk relevance to query
  - Alert on low retrieval quality (BM25 score below configurable threshold)
- Implement `all-mpnet-base-v2` chunk-query similarity scorer
  - Cosine similarity between query embedding and each retrieved chunk embedding
  - CUSUM-based regression alerting on retrieval quality over session
- Implement `MiniCheck-Flan-T5-Large` claim-document grounding (sentence-level)
  - Segment generated response into claims
  - For each claim: verify grounding against retrieved context using MiniCheck-Flan-T5-Large
  - Per-claim verdict: supported / unsupported / partially-supported
  - Aggregate faithfulness score = supported_claims / total_claims
- Implement named entity hallucination detector
  - Extract entities (names, dates, numbers) from generated response
  - Cross-reference each entity against retrieved context
  - Flag entities not present in context as potential hallucinations
- Integrate RAG pipeline with dashboard Failure Analysis view
- Write integration tests with synthetic RAG traces

### 3.1b Shared State Debugging

> Deferred from Phase 2 per v4 scope decision. Formerly "Transactive Memory Observability."

- Implement `context.write` / `context.read` / `context.miss` event types in SDK
- Add shared state event capture to all framework SDKs
- Implement Memory Map dashboard view: visualize which agents wrote/read shared context
- Answer the question "Why didn't Agent B know what Agent A told it?" from trace data
- Write integration tests with synthetic shared-state workflows

### 3.2 AISPM — AI Security Posture Management

- Implement risk scoring engine (0–1000 scale)
  - Input factors: tool permissions, agent access scope, historical error rate, eval scores
  - Rolling risk score updated per trace
- Implement policy engine: configurable agent access control thresholds
  - Example: "agent with risk score > 700 cannot invoke external tool"
- Implement predictive blast radius estimation
  - Based on tool permissions + historical behavior + graph topology
- Display AISPM risk dashboard view
- Integrate with circuit breaker: `risk_score_threshold` trigger type

### 3.3 eBPF Security Sidecar (Linux/Kubernetes only)

> Complements (does not replace) SDK instrumentation. Captures kernel-level events for security visibility.

- Design eBPF program using `libbpf` + BPF CO-RE for kernel version portability
- Implement kernel event capture: `execve`, `open`, socket events, file descriptor ops
- Implement trace context injection: read `trace_id` from process env or named pipe
- Implement event correlator: kernel events → SDK span enrichment
- Containerize as privileged Kubernetes sidecar
- Add to Docker Compose as `--profile ebpf` (Kubernetes only in practice)
- Write Helm chart for Kubernetes deployment
- Document security requirements: privileged pod, kernel version ≥ 5.4

### 3.4 Enterprise Compliance

- Begin SOC 2 Type II preparation (engage auditor)
- Implement comprehensive audit logging (all data access, rule changes, alert dispatches)
- Implement RBAC (role-based access control) for Pro/Enterprise
- Write air-gap deployment guide:
  - Private registry image pull instructions
  - Model bundle pre-baking verification
  - Network policy documentation (zero egress)
- Implement `PULSETRACE_SLIM_MODE` hard enforcement (all external calls blocked)
- Security penetration test (engage external firm)

### 3.5 MCP Registry Listing

- Package PulseTrace MCP server integration as a formal MCP server specification
- Submit listing to Anthropic MCP registry
- Write MCP registry listing description emphasizing LLM-free tracing angle
- Verify: TraceContext propagation follows MCP protocol specification

### 3.6 Optional Rust Hot-Path Optimizer

> Triggered only if collector throughput regularly exceeds 50M spans/week.
> Not a Phase 3 default — a data-driven performance escape valve.

- Evaluate Go collector P99 under sustained enterprise load
- If GC pauses cause measurable span drops: rewrite critical ingestion path in Rust
- Implement Rust hot-path with same external interface (no API changes)
- Validate: load test passes 10K+ spans/sec with P99 <2ms
- Ship as collector binary variant (Go default; Rust opt-in via env var)

---

## Ongoing Tasks

### Community

- Monitor GitHub Issues weekly; triage and respond within 48 hours
- Monitor LangChain Discord, AutoGen GitHub, CrewAI Discord for relevant discussions
- Publish weekly or bi-weekly dev updates to GitHub Discussions
- Respond to Hacker News comments on published content
- Track first 10 external contributors; acknowledge in changelog

### Model Versioning

- Define model versioning policy (decision needed from Open Question E-3):
  - Option A: model updates follow product release cycle (simpler, predictable)
  - Option B: separate model versioning mechanism (more complex, faster model updates)
  - **Recommendation: Option A for Phase 1-2. Revisit if models update faster than product.**
- Implement `pt:kv:model_bundle_version` key in Redis (current bundle semver)
- Document model update procedure in `CONTRIBUTING.md`
- Add model bundle checksum verification on container startup

### OTel SIG Spec Tracking

- Subscribe to [opentelemetry/semantic-conventions](https://github.com/open-telemetry/semantic-conventions) GitHub releases
- Review GenAI SIG attribute changes monthly
- Update OTel adapter layer within one release cycle of any breaking change
- Maintain changelog entry for each OTel SIG compatibility update

### Internal Load Testing

- Build synthetic load generator: configurable agents × spans/sec × frameworks
- Run load test monthly: 10,000 spans/sec for 30 minutes; record P99 latencies
- Run eval engine throughput test: 1,000 spans/sec through all three tiers
- Track memory footprint of Go collector under sustained load; document GC pause behavior
- Document results in `Docs/load-testing/` with date and hardware specs

### KPI Tracking

- Implement anonymous telemetry ping (opt-out, clearly documented)
  - Ping frequency: weekly per installation
  - Payload: `{installation_id: hash, version: semver, eval_tier_max: int, framework_sdks: list}`
  - No trace data, no payload data, no agent names — only feature flags and version
- Build internal KPI dashboard (separate from product; internal-only)
- Track weekly: GitHub stars, WAI, eval count, estimated cost savings, MRR
- Publish monthly KPI summary to founders' journal (private)

---

## Milestone Checkpoints

### Week 2 Checkpoint


| Item                     | Target     | Pass Criteria                                                              |
| ------------------------ | ---------- | -------------------------------------------------------------------------- |
| Product name             | Finalized  | Domain registered, PyPI namespace reserved                                 |
| LangGraph callback spike | Documented | `Docs/spikes/langgraph-callback-depth.md` exists and covers all hook types |
| OTel attribute mapping   | Documented | `Docs/spikes/otel-attribute-mapping.md` exists                             |
| Eval model benchmarks    | Published  | GitHub Gist with accuracy + latency results for all 4 models               |
| Dev environment          | Set up     | All developers can run test suite locally                                  |
| Language decision (Go vs Rust spike) | Made | 2-day spike completed; Go selected as collector language |


### Week 10 Checkpoint


| Item                   | Target    | Pass Criteria                                                       |
| ---------------------- | --------- | ------------------------------------------------------------------- |
| `pulsetrace-core`      | Published | v0.1.0 on PyPI; CI green                                            |
| `pulsetrace-langgraph` | Published | v0.1.0 on PyPI; one real trace captured                             |
| `pulsetrace-autogen`   | Published | v0.1.0 on PyPI                                                      |
| `pulsetrace-crewai`    | Published | v0.1.0 on PyPI                                                      |
| Tier 1 eval engine     | Running   | Schema validation + token Z-scores + SHA-256 stall detection active |
| Docker Compose         | Working   | `docker compose up` starts full stack on clean machine              |
| Content                | Published | At least 1 article live (LLM-free eval cost analysis preferred)     |
| Discovery interviews   | Completed | 20 interviews; "LLM eval too expensive" mentioned unprompted        |
| GitHub stars           | 200+      |                                                                     |


### Month 5 Checkpoint


| Item                        | Target     | Pass Criteria                                                  |
| --------------------------- | ---------- | -------------------------------------------------------------- |
| Go collector                | Deployed   | Replaces Python placeholder; load test passes at 10K spans/sec |
| Tier 2 eval engine          | Active     | MiniLM loop convergence detection running; <15ms P99           |
| Dashboard                   | Deployed   | All 6 views functional; Agent Graph live update working        |
| Documentation               | Published  | README, SDK guides, API reference, deployment guide            |
| Show HN                     | Submitted  | Post live; >50 points                                          |
| GitHub stars                | 1,000–1,500 |                                                               |
| Weekly active installations | 300+        |                                                               |
| Weekly LLM-free evaluations | 5,000+      |                                                               |
| Content published           | 10+ pieces  |                                                               |


### Month 10 Checkpoint


| Item                        | Target          | Pass Criteria                                                       |
| --------------------------- | --------------- | ------------------------------------------------------------------- |
| Phase 2                     | Complete        | Circuit Breaker API, Tier 3 eval, MCP/A2A full tracing all deployed |
| Pro Cloud                   | Launched        | Billing active; first paying teams onboarded                        |
| GitHub stars                | 3,500+          |                                                                     |
| Weekly active installations | 1,200+          |                                                                     |
| Weekly LLM-free evaluations | 100,000+        |                                                                     |
| Pro Cloud teams             | 100+            |                                                                     |
| MRR                         | $7,500+         |                                                                     |
| Enterprise pipeline         | 5+ active deals |                                                                     |


### Month 16 Checkpoint


| Item                        | Target             | Pass Criteria                                                     |
| --------------------------- | ------------------ | ----------------------------------------------------------------- |
| Phase 3                     | Complete           | RAG faithfulness pipeline, AISPM, eBPF sidecar, SOC 2 in progress |
| MCP registry                | Listed             | Listing live and driving organic discovery                        |
| GitHub stars                | 8,000+             |                                                                   |
| Weekly active installations | 3,000+             |                                                                   |
| Weekly LLM-free evaluations | 2,000,000+         |                                                                   |
| Pro Cloud teams             | 300+               |                                                                   |
| MRR                         | $30,000+           |                                                                   |
| Enterprise closed           | ≥1 signed contract |                                                                   |
| Fundraising decision        | Made               | If traction > trigger threshold: pursue $500K–$1.5M pre-seed      |


---

## Dependency Graph (Phase 1 Critical Path)

```
  Phase 0 complete (data models finalized)
          │
          ├─── pulsetrace-core (1.1)
          │         │
          │         ├─── pulsetrace-langgraph (1.2) ──────────────┐
          │         ├─── pulsetrace-autogen (1.3)   ──────────────┤
          │         ├─── pulsetrace-crewai (1.4)    ──────────────┤
          │         └─── pulsetrace-openai-agents (1.4b) ─────────┤
          │                                                        │
          ├─── Python Collector (1.5)                             │
          │         │                                             │
          │         └─── Go Collector (1.6) [replaces 1.5]       │
          │                                                        │
          ├─── Storage Backend (1.10)                             │
          │         │                                             │
          │         ├─── Agent Graph Analyzer (1.7) ─────────────┤
          │         ├─── Eval Engine Tier 1 (1.8) ───────────────┤
          │         ├─── Eval Engine Tier 2 (1.9) ───────────────┤
          │         └─── FastAPI Server (1.11) ──────────────────┤
          │                   │                                   │
          │                   └─── React Dashboard (1.12) ────────┤
          │                                                        │
          └─────────────────────────────────────────────────────┘
                                                                  │
                                    Docker Compose (1.13) ────────┘

  Blocking relationships:
  - 1.1 SpanEmitter interface must be stable before any framework SDK (1.2–1.4b) is published
  - 0.3 (LangGraph spike) must complete before 1.2 (LangGraph SDK hooks finalized)
  - 0.5 (model benchmarks) must complete before 1.9 (Tier 2 model selection confirmed)
  - 1.10 (storage) must complete before 1.7, 1.8, 1.9, 1.11 can write data
  - 1.5 (Python collector) must complete before 1.7 and 1.8 have data to process
  - 1.11 (FastAPI) must complete before 1.12 (dashboard has endpoints to call)
  - All Phase 1 services must complete before 1.13 (Docker Compose) can be tested end-to-end
  - 1.15 (documentation) and 1.16 (content) do NOT block shipping but must precede public launch
```

---

## Open Questions — Resolution Track

> Source: Launch Plan v4.0 §13. Each question has a recommended decision.


| #       | Question                                                       | Recommended Decision                                                                                                                                                                             | Resolved? |
| ------- | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------- |
| **N-1** | Final brand name (PulseTrace is placeholder; Alibaba conflict) | Research 5 candidates Week 1; pick by end of Week 2. Domain must be available.                                                                                                                   | `[ ]`     |
| **E-1** | Tier 3 opt-in vs. opt-out (1.1GB download friction)            | **Explicit opt-in required.** `docker compose --profile tier3 up` prompt with size warning. Never auto-download.                                                                                 | `[ ]`     |
| **E-2** | Evaluation result visibility in OTel export                    | **Yes — expose as span attributes.** Namespace: `pt.eval.`*. Makes PulseTrace evaluations queryable in Jaeger/Grafana Tempo. Implement in Tier 1+2 eval engine (Phase 1).                        | `[ ]`     |
| **E-3** | LLM fallback opt-in for specific evaluation tasks              | **Allow but off by default.** Environment variable `PULSETRACE_EVAL_LLM_FALLBACK_KEY` (empty = disabled). Risk: dilutes "zero LLM calls" positioning if publicized. Do not mention in marketing. | `[ ]`     |
| **T-1** | LangGraph callback depth (Week 1 spike)                        | *Answer determined by spike 0.3*                                                                                                                                                                 | `[ ]`     |
| **T-2** | Model update strategy                                          | **Follow product release cycle.** Update bundled models alongside product minor releases. Announce in changelog. Revisit if any model updates faster than quarterly. Resolved direction: Follow product release cycle (Option A) | `[ ]`     |
| **B-1** | Fundraising trigger                                            | If by Month 12: GitHub stars ≥ 2,000 AND MRR ≥ $3,000 AND ≥1 enterprise inbound inquiry → pursue $500K–$1.5M pre-seed. Document trigger formally now to avoid hindsight bias.                    | `[ ]`     |
| **B-2** | MCP registry listing                                           | **Yes — list after Phase 2 ships** (full MCP/A2A tracing complete). Registry listing drives organic discovery from MCP-native builders.                                                          | `[ ]`     |
| **B-3** | OSS model licensing                                            | Verify Apache 2.0 for all 4 models before Phase 1 launch. Block launch if any model has incompatible license. Assign to Week 2 (part of spike 0.5).                                              | `[ ]`     |
| **L-1** | Go vs Rust language decision | Run 2-day spike (Go and Rust). If Go velocity is 2x+ faster, choose Go. If deeply Rust-proficient, penalty shrinks. Week 1 decision. | `[ ]` |
| **E-4** | Tier 4 LLM fallback task whitelist | Document which tasks recommend LLM fallback: open-ended quality assessment, rubric scoring, mathematical fact-checking. Phase 2. | `[ ]` |
| **E-5** | Model update inclusion (Paladin-mini, ModernBERT) | Evaluate Paladin-mini for mathematical fact-checking; ModernBERT as DeBERTa replacement for long-context NLI. Phase 2 evaluation cycle. | `[ ]` |


