# PulseTrace — Codebase Explained

> A comprehensive, prose-heavy explanation of the PulseTrace multi-agent observability platform. This documentation is designed to be read like a technical book — you should be able to understand the entire project without reading source code.

---

## What Is PulseTrace?

PulseTrace is a self-hosted, open-source observability platform for production multi-agent AI systems. It instruments LangGraph, AutoGen, CrewAI, OpenAI Agents SDK, and custom frameworks to provide real-time topology analysis, loop detection, cascading failure attribution, per-agent cost tracking, and semantic evaluation — all within the customer's infrastructure with zero data egress.

---

## Table of Contents

### Foundations

| Document | Summary |
|----------|---------|
| [01 — Overview](01-overview.md) | What PulseTrace is, why it exists, the problem it solves, the seven failure modes it detects, and the three architectural commitments that differentiate it from competitors. **Start here.** |
| [02 — Tech Stack](02-tech-stack.md) | Every language, framework, library, and tool used in the project — why each was chosen, where it appears, and how the choices form a coherent system. |
| [03 — Architecture](03-architecture.md) | System design diagram, component boundaries, service communication patterns, and the three deliberate architectural trade-offs (streaming over batch, separation of concerns, Redis over Kafka). |

### Features & Data

| Document | Summary |
|----------|---------|
| [04 — Features & Capabilities](04-features.md) | What the system does from a user perspective: instrumentation, agent graph visualization, three-tier loop detection, cascading failure analysis, cost attribution, session degradation detection, hybrid evaluation, MCP/A2A tracing, circuit breakers, shared state debugging, AISPM, RAG faithfulness, and the plugin architecture. |
| [05 — Data Flows](05-data-flows.md) | Five detailed end-to-end data flows: span ingestion (SDK → dashboard), loop detection → alert → dashboard, tiered evaluation escalation, MCP cross-boundary tracing, and dual-write storage migration. |

### Design & Patterns

| Document | Summary |
|----------|---------|
| [06 — Design Patterns & Decisions](06-design-patterns.md) | Twelve recurring patterns with rationale: protocol-based plugins, tiered evaluation chain, producer-consumer workers, sharded batching, idempotent writes, streaming architecture, context managers, defense-in-depth auth, dual-write strategy, in-memory graph with async lock, slot-based dashboard plugins, and fail-silent external calls. |

### Module Deep Dives

| Document | Summary |
|----------|---------|
| [07 — SDKs](07-modules/sdks.md) | All six instrumentation packages: core (exporter, tracer, models, context, plugin protocol), LangGraph, AutoGen, CrewAI, OpenAI Agents, and MCP Server. Design constraints, hook mechanisms, and why callback-only instrumentation. |
| [07 — Collector](07-modules/collector.md) | Three collector implementations (Go, Rust, Python): ingestion pipeline, sharded batching, Redis publishing, plugin system. Why three implementations and when each is used. |
| [07 — Analyzer](07-modules/analyzer.md) | Agent graph analyzer: in-memory graph builder, four algorithms (DFS cycles, BFS cascades, SHA-256 stalls, session FSM), storage integration. Why in-memory graph and how it rebuilds after crash. |
| [07 — Eval Engine](07-modules/eval-engine.md) | Tiered evaluation engine: pipeline orchestration, Tier 1 (schema, tokens, isolation forest, stalls), Tier 2 (drift, convergence), Tier 3 (entailment, faithfulness), Tier 4 (LLM fallback), circuit breaker engine, RAG pipeline. Why cheap-first escalation saves 60–80% cost. |
| [07 — API Server](07-modules/api-server.md) | FastAPI server: auth/RBAC, middleware stack, 15+ routers (traces, evaluations, agents, sessions, alerts, circuit breakers, billing, AISPM, KPI), WebSocket bridge, pricing, slim mode, audit. |
| [07 — Dashboard](07-modules/dashboard.md) | React SPA: 10 views (agent graph, trace timeline, failure analysis, loop alerts, cost attribution, session analytics, memory map, AISPM risk, latency, Tier 4 usage), API client, WebSocket reconnection, plugin registry. |
| [07 — eBPF & AISPM](07-modules/ebpf-aispm.md) | eBPF kernel sidecar (syscall capture, PID-trace correlation) and AISPM (risk scoring, policy engine, blast radius estimation). Why these exist together for security posture management. |
| [07 — Storage](07-modules/storage.md) | TimescaleDB (hypertables, indexing, retention), ClickHouse (adapter, dual writer, migration), Redis key schema. Why TimescaleDB for time-series, ClickHouse for high-volume analytics, and the dual-write migration strategy. |

### Operations

| Document | Summary |
|----------|---------|
| [08 — Cross-Cutting Concerns](08-cross-cutting.md) | Auth (API key + JWT + RBAC), error handling (per-layer strategy), configuration (env vars + compose profiles), logging (structured + audit), data privacy (payload redaction, context tracker, eval audit trail), testing (pytest + pre-commit + CI). |
| [09 — Infrastructure](09-infrastructure.md) | Docker Compose architecture, deployment modes (local, production, air-gap, slim), Dockerfiles, CI/CD pipelines, Kubernetes (eBPF Helm chart only). |
| [10 — Development Guide](10-development-guide.md) | Setup instructions, project structure, running services, executing tests, code quality tools, common development tasks (adding endpoints, views, evaluators, framework SDKs). |

### Reference

| Document | Summary |
|----------|---------|
| [11 — Glossary](11-glossary.md) | Every key term, concept, and abbreviation: A2A, AISPM, agent graph, circuit breaker, CUSUM, DFS/BFS, drift detection, eBPF, entailment, faithfulness, FSM, hypertable, isolation forest, MCP, OTLP, RAG, RBAC, span, tier 1–4, traceparent, z-score, and more. |

---

## Suggested Reading Order

### For a new developer joining the team:
1. [01 — Overview](01-overview.md) → understand what we're building
2. [03 — Architecture](03-architecture.md) → understand how components connect
3. [05 — Data Flows](05-data-flows.md) → follow data through the system
4. [10 — Development Guide](10-development-guide.md) → set up and contribute
5. Module deep dives for the area you're working on

### For a technical reviewer or architect:
1. [01 — Overview](01-overview.md) → problem statement and differentiation
2. [06 — Design Patterns](06-design-patterns.md) → architectural decisions and trade-offs
3. [03 — Architecture](03-architecture.md) → system design
4. [02 — Tech Stack](02-tech-stack.md) → technology choices and rationale

### For someone explaining the project to others:
1. [01 — Overview](01-overview.md) → the pitch
2. [04 — Features](04-features.md) → what it does
3. [11 — Glossary](11-glossary.md) → reference for any term that comes up
4. [06 — Design Patterns](06-design-patterns.md) → answers to "why is it built this way?"

---

*Generated April 2026. File citations refer to paths relative to the PulseTrace project root.*
