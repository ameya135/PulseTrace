# Features (agent-assisted)

## 2026-04-15

- **Comprehensive codebase documentation:** Full `docs/codebase-explained/` folder with 11 prose-heavy documents totaling ~15,000 words covering: project overview and differentiators, tech stack with rationale for every choice, system architecture with diagrams, 13 features explained from user perspective, 5 traced data flows (span ingestion, loop detection, tiered evaluation, MCP tracing, dual-write migration), 12 design patterns with trade-offs, 8 module deep dives, cross-cutting concerns, infrastructure/deployment guide, development guide, and a comprehensive glossary. Includes suggested reading orders for different audiences.

- **Codebase Explainer skill:** Personal Cursor skill (`~/.cursor/skills/codebase-explainer/`) that produces deep, prose-heavy documentation of any codebase. Generates a `docs/codebase-explained/` folder with files covering: project overview, tech stack, architecture, features, data flows, design patterns, per-module deep dives, cross-cutting concerns, infrastructure, and development guide. Adapts output to audience (onboarding dev, architect, general). Emphasizes narrative over code with file citations, text-based diagrams, and cross-linked documents. Includes `reference.md` with reusable section templates.

## 2026-04-13

- **Lint / pre-commit hygiene:** Repository changes to satisfy **Ruff** (import layout, `Annotated` FastAPI query params, `ANN401`/`B008`/`E501`/`UP045`, targeted **`S608`** policy via per-file ignore for vetted dynamic SQL) and **mypy** (invalid f-string in Tier 3 model loader). No new product features.

## 2026-04-12

- **Gap-analysis implementation:** Critical dashboard/API integration fixes: WebSockets use **`/api/v1/ws/*`**, optional **`api_key` query param** for browser auth, Vite **`/api` proxy with `ws: true`**, nginx **`/api/`** WebSocket upgrade headers. **Agent Graph** connects to live graph stream and merges updates; analyzer publishes **`pt:graph:{session_id}`** and **`pt:session:{id}:hashes` / `pt:session:{id}:stats`** in Redis; loop detection writes **`operational_alerts`** and **`pt:stream:alerts`**. **Sessions** list/detail return **`status`**, **`start_time`/`end_time`**, **`span_count`** aligned with the dashboard. **`GET /traces`** supports **`start_after`** / **`end_before`**. **`GET /alerts`** reads **`operational_alerts`** with **`session_id`** filter. **Eval** enriches **`span_bridge`** (parent, cost, duration, status); **`CircuitBreakerEngine`** runs in **`eval/main.py`** with DB session factory; warn/fail evals persist as alerts. **AISPM policies** stored in **`aispm_policies`** table with startup reload. **Go collector** **`PULSETRACE_SPAN_PROCESSORS`** pipeline (`ProcessorChain` + registry). **SDK:** LangGraph **`on_state_update`**, OpenAI Agents **`decision`** message op. **Roadmap:** **`Docs/roadmap/prioritized-features.md`**.

## 2026-04-11

- **Production-scale ingest & reliability:** Collector supports OTLP **protobuf over HTTP**, bounded request bodies, drop metrics + structured ingest stats, sharded batching, async Redis pipeline, and ingest latency histograms. Python SDK **`BatchExporter`** batches exports with exponential backoff retry. Analyzer keeps spans without `pt.session.id` via deterministic synthetic sessions. Optional **ClickHouse** dual-write on span insert and API read path when `PULSETRACE_STORAGE_MODE=clickhouse` (or `PULSETRACE_READ_SPANS_FROM_CLICKHOUSE`). Dashboard **Trace Explorer**, **Latency** analytics, and **Cost Attribution** filters (model, agent, cost range, dates).

- **Subagent-as-tool tracing:** PulseTrace now has first-class support for agent/subgraph invocations performed as tools. `subagent_invocation` spans can be emitted from LangGraph-side instrumentation, collector fan-out turns them into graph events using `pt.subagent.id`, the analyzer persists them as `tool_call` edges with counts, the Agent Graph view renders them with a dotted visual treatment, and the Trace Timeline now shows parent/child span nesting so delegation hierarchies are visible.

- **Repository layout:** `dashboard/node_modules` is no longer tracked (install deps locally); `dashboard/dist/` is gitignored; `analyzer` bytecode is not tracked. Aligns with standard Node/Python practices and smaller clones.

- **Docker stack session list:** Compose `api` service receives `PULSETRACE_API_KEY` (default `pulsetrace-local-dev`); dashboard image is built with matching `VITE_PULSETRACE_API_KEY` so nginx-proxied `/api/v1` calls authenticate and sessions/traces load.

- **Analyzer Timescale updates (asyncpg):** `GraphStorage.update_workflow_trace` uses typed **`CAST`** on **`end_time`** and **`duration_ms`** parameters so the analyzer stays up while merging span aggregates into **`workflow_traces`**.

- **Supervisor and hierarchical agent-graph coverage:** `agent_tests/supervisor_research_math.py` and `agent_tests/hierarchical_content_team.py` now wire `build_langgraph_agent_callback_handler()` into `traced_invoke(...)` with allowlisted graph-agent ids, so the dashboard can show supervisors and non-tool agents instead of only workers that emitted wrapped tool spans.

- **LangGraph callback robustness:** **`agent_tests/instrumentation.py`** **`_resolve_chain_node_name`** handles **`serialized is None`** (same pattern as **`metadata or {}`**) so **`PulseTraceLangGraphAgentCallbackHandler.on_chain_start`** no longer raises **`NoneType ... get`** on internal LangGraph chains.

- **LangGraph per-node tracing (agent tests):** `LangGraphTracer` supports **`span_key`** on agent start/end and **`error`** on end; `agent_tests` adds **`PulseTraceLangGraphAgentCallbackHandler`** + **`build_langgraph_agent_callback_handler()`** for allowlisted swarm/supervisor agent names; **`traced_invoke`** attributes handoffs to the **`AIMessage`** agent when available; **`swarm_customer_support`** wires the callback into **`invoke`** config so the dashboard **Agent Graph** can show triage / flight / hotel nodes.

- **API container install order:** Docker build installs local **`pulsetrace-aispm`** from **`aispm/`** before **`pulsetrace-api`**, matching monorepo layout and avoiding PyPI lookup for an unpublished package.

- **Dashboard image build reliability:** Vite/TS env typings (`vite-env.d.ts`, `vite/client` in `tsconfig`), React Flow v12-correct custom node types, and Recharts tooltip generics so `npm run build` succeeds in Docker and CI.

## 2026-04-08

- **Analyzer OTLP → TimescaleDB:** Consumes `pt:stream:spans` / `pt:stream:events`, maps OTLP JSON to `spans` rows, upserts `workflow_traces` and `agent_graphs` so the dashboard shows sessions and traces without manual seeding when the analyzer service runs with DB + Redis.

- **Root env templates:** `.env.example` (tracked) and `.env` (gitignored) document `PULSETRACE_API_KEY`, database/Redis URLs, OTLP endpoint, and OpenAI/OpenRouter variables for API + agent tests (OpenRouter: `OPENAI_BASE_URL`, `OPENROUTER_API_KEY`, optional `OPENROUTER_EXTRA_BODY_JSON`).

- **TimescaleDB host port 5433 + API default URL:** Docker maps TimescaleDB to `127.0.0.1:5433` to avoid clashes with a local Postgres on 5432; `api/db.py` defaults to that URL for local `uvicorn`; `scripts/run-api-local.fish` starts DB + API.
- **DB migrations script:** `scripts/apply_db_migrations.sh` applies migrations when init scripts did not run; **`scripts/sql/repair_001_after_spans.sql`** repairs partial schema when `spans` exists but `workflow_traces` and other 001 objects do not (avoids `relation "spans" already exists`).
- **Dashboard + agent test demo path:** Vite proxies `/api` and `/ws` to port 8000; optional `VITE_PULSETRACE_API_KEY` for API auth; `scripts/seed_workflow_trace_demo.sh` seeds DB rows so hierarchical LangGraph runs appear under session/trace selectors (Agent Graph, Trace Timeline).
- **OTLP exporter logging:** First HTTP export failure emits a single warning (endpoint + error); later failures are DEBUG-only so agent tests without a local collector are not flooded with urllib tracebacks.
- **Swarm orphaned `tool_call_id` repair:** Message-sanitizer middleware (`_repair_orphaned_tool_calls`) that injects synthetic `ToolMessage` placeholders for tool calls left without responses after swarm handoffs, preventing OpenAI 400 errors in multi-agent swarm workflows.
- **`agent_tests` LangGraph demos:** Runnable multi-agent workflows (supervisor, swarm with handoffs, nested supervisors) instrumented with `LangGraphTracer` + OTLP exporter; tool wrappers and `traced_invoke()` bridge high-level LangGraph APIs to PulseTrace spans; `run_all.py` batch runner; `OPENAI_BASE_URL` + `OPENROUTER_API_KEY` / `OPENAI_API_KEY` for OpenRouter or OpenAI.

## 2026-04-07

- **Operational safety:** Configurable insecure-dev mode for auth; WebSocket credential checks; stricter Stripe webhook handling.
- **Tracing:** MCP outbound headers aligned with recorded spans; improved W3C parent-id handling.
- **Eval service:** End-to-end span consumption with evaluation results published to Redis stream `pt:stream:eval_results`.
- **Collector:** Redis URL parsing in Go; OTLP protobuf ingestion path in Python placeholder.
- **AISPM:** Risk scoring API, blast-radius endpoint, in-memory policies, dashboard Security tab; circuit breakers support `risk_score_threshold` with `max_risk_score` condition.
- **eBPF sidecar:** Go PID→trace correlator, BPF execve skeleton, Docker/Helm/docs under `ebpf/`.
- **Phase 3.3+ (worktree):** eBPF multi-syscall programs + Redis kernel event stream + registration API; API audit log + RBAC matrix + SLIM_MODE; MCP registry spec + traceparent tests; Rust collector optional binary; internal KPI route; anonymous telemetry + model bundle versioning helpers; load-testing script + Chunk 8 ops templates.
- **Audit follow-through (worktree):** Circuit breaker migration `002_*`; AISPM scope/tool permission policy checks; agent cost-trend API + dashboard chart; dual-writer primary+CH for eval results; broader CI jobs; load baseline recorder + dated results markdown for stub HTTP endpoint.
