# 02 — Tech Stack & Tooling

This section catalogs every language, framework, library, and tool used in PulseTrace, explains **why** each was chosen, and identifies where in the codebase it appears.

---

## Languages

### Python 3.11+

**Where:** SDKs, API server, analyzer, evaluation engine, storage adapters, AISPM, agent tests.
**Why:** Python dominates the AI/ML ecosystem. Every target framework (LangGraph, AutoGen, CrewAI, OpenAI Agents SDK) is Python-native. Choosing Python for the instrumentation SDKs means zero friction — users pip-install and instrument in the same language they're already writing agents in. The server-side services (API, analyzer, eval) benefit from the rich async ecosystem (asyncio, FastAPI, SQLAlchemy async).

### Go

**Where:** `collector/go/` — the high-throughput span collector.
**Why:** Go was chosen for the collector because it offers **predictable latency, native concurrency (goroutines), and fast compilation**. The collector is the hottest path in the system — it must sustain 10,000+ spans/second at sub-5ms P99 latency. Go's goroutine model maps naturally to the concurrent ingestion pattern (multiple gRPC/HTTP connections publishing to Redis). Go also has excellent OpenTelemetry ecosystem support (`go.opentelemetry.io/collector` patterns).

### Rust

**Where:** `collector/rust/` — Phase 3 high-performance collector variant.
**Why:** Rust is the escape valve if Go's garbage collector becomes a bottleneck at extreme throughput (>50M spans/week). The Rust collector is a **data-driven optimization decision**, not premature — it ships only if the Go collector's GC pauses cause measurable span drops at scale. Rust eliminates GC entirely, offering deterministic latency at the cost of slower development velocity.

### TypeScript

**Where:** `dashboard/` — the React SPA.
**Why:** TypeScript provides compile-time safety for a moderately complex single-page application with real-time WebSocket updates, graph rendering, and multiple data views. The React ecosystem is the standard for interactive dashboards.

### C (eBPF)

**Where:** `ebpf/bpf/trace_agent.bpf.c` — kernel-level security sidecar.
**Why:** eBPF programs must be written in a restricted subset of C that compiles to BPF bytecode. There is no alternative language for kernel tracepoint programs.

---

## Core Frameworks & Libraries

### FastAPI (Python API Server)

**Where:** `api/main.py` and all routers.
**Why:** FastAPI was chosen over Django REST or Flask for three reasons: (1) native async support via Starlette, which is critical when the API bridges Redis streams to WebSocket clients; (2) automatic OpenAPI/Swagger documentation at `/api/docs`; (3) Pydantic integration for request/response validation, which aligns with the Pydantic-based data models used across the entire Python codebase.

### SQLAlchemy Async (asyncpg)

**Where:** `api/db.py`, all routers, `analyzer/storage.py`.
**Why:** SQLAlchemy is the standard Python ORM/toolkit. The async variant with `asyncpg` allows the FastAPI server and analyzer to issue non-blocking database queries. Connection pooling (`pool_size=10, max_overflow=20`) prevents connection exhaustion under load.

### Pydantic v2

**Where:** Every Python module — data models (`models.py`), API request/response schemas, evaluation results, circuit breaker rules.
**Why:** Pydantic v2 is significantly faster than v1 and provides runtime type validation. PulseTrace uses Pydantic as the **canonical schema definition** — all SQL tables and TypeScript interfaces are derived from these models, ensuring consistency.

### OpenTelemetry (OTel)

**Where:** SDK exporter, collector receivers, span models, attribute conventions.
**Why:** OTel is the industry standard for observability instrumentation. By emitting OTel-native spans (following the GenAI SIG semantic conventions), PulseTrace integrates with the broader observability ecosystem. Users can send PulseTrace spans to any OTel-compatible backend, and the collector can receive spans from any OTel-compliant SDK.

### Redis (Streams + Key-Value)

**Where:** `infra/docker-compose.yml` (`redis:7-alpine`), all stream producers/consumers.
**Why:** Redis Streams provide a lightweight, high-throughput message bus between the collector and downstream consumers (analyzer, eval engine, WebSocket bridge). Unlike Kafka, Redis requires zero configuration for a single-node deployment, aligning with the "single-command deployment" commitment. Redis also serves as a fast key-value cache for agent graph snapshots, session state hashes, and CUSUM statistics.

### TimescaleDB (PostgreSQL + TimescaleDB Extension)

**Where:** `infra/docker-compose.yml`, `infra/db/migrations/`, all DB access.
**Why:** Spans are inherently time-series data — they arrive continuously and are queried by time range. TimescaleDB's hypertable feature automatically partitions by time, making range queries fast and enabling automatic data retention policies (default: 30 days). It runs as a PostgreSQL extension, so all standard PostgreSQL tooling (pg_dump, pgAdmin, SQLAlchemy) works unchanged.

### ClickHouse (Optional Analytics Backend)

**Where:** `storage/clickhouse_adapter.py`, `storage/dual_writer.py`, `infra/db/clickhouse/`.
**Why:** When span volume exceeds ~50M/week, TimescaleDB's row-oriented storage becomes a bottleneck for analytical queries (aggregations over millions of spans). ClickHouse is a columnar store optimized for exactly this workload. The Langfuse acquisition by ClickHouse (January 2026) validates this architecture choice. PulseTrace supports a **dual-write** migration mode that writes to both TimescaleDB and ClickHouse simultaneously for zero-downtime migration.

### React + React Flow + Recharts

**Where:** `dashboard/src/`.
**Why:** React is the standard for interactive SPAs. **React Flow** was chosen specifically for the agent graph visualization — it handles node/edge rendering, layout, zooming, and panning out of the box, which is essential for rendering complex multi-agent topologies. **Recharts** handles the chart views (cost attribution pie charts, CUSUM drift lines, latency histograms).

### Sentence Transformers (MiniLM, mpnet)

**Where:** `eval/tier2/model_loader.py`, `eval/tier2/drift.py`, `eval/tier2/loop_convergence.py`.
**Why:** These models (all-MiniLM-L6-v2 at 22MB, all-mpnet-base-v2 at 420MB) provide high-quality sentence embeddings for semantic comparison at a fraction of the cost and latency of LLM-based evaluation. They enable loop convergence detection (are agent outputs converging to the same thing?) and session drift detection (is quality degrading over time?) without any API calls.

### DeBERTa-v3-base and MiniCheck-Flan-T5-Large

**Where:** `eval/tier3/entailment.py`, `eval/tier3/faithfulness.py`.
**Why:** Tier 3 NLI (Natural Language Inference) evaluation requires models that can reason about entailment ("does the output follow from the input?") and factual grounding ("are the claims in the output supported by the source documents?"). DeBERTa-v3-base handles entailment; MiniCheck-Flan-T5-Large handles claim-level fact-checking. Both run on CPU, keeping the air-gap commitment intact.

---

## Build & Development Tools


| Tool                        | Purpose                                                       | Where                                                 |
| --------------------------- | ------------------------------------------------------------- | ----------------------------------------------------- |
| **uv**                      | Python package manager and workspace management               | `pyproject.toml` (workspace root), `uv.lock` files    |
| **Ruff**                    | Python linter and formatter (replaces flake8 + black + isort) | `pyproject.toml` `[tool.ruff]` section                |
| **mypy**                    | Static type checking (strict mode)                            | `pyproject.toml` `[tool.mypy]` section                |
| **pytest + pytest-asyncio** | Test framework for async Python code                          | `dependency-groups.dev` in `pyproject.toml`           |
| **Vite**                    | Frontend build tool for the React dashboard                   | `dashboard/vite.config.ts`                            |
| **Docker + Docker Compose** | Containerization and local orchestration                      | `infra/docker-compose.yml`, per-service Dockerfiles   |
| **GitHub Actions**          | CI/CD: linting, testing, doc generation, PyPI publishing      | `.github/workflows/ci.yml`, `docs.yml`, `publish.yml` |
| **pre-commit**              | Git hook runner for linting before commit                     | `.pre-commit-config.yaml`                             |
| **Make**                    | Build automation for eBPF and infrastructure tasks            | `ebpf/Makefile`, `infra/Makefile`                     |
| **Helm**                    | Kubernetes deployment for eBPF sidecar                        | `ebpf/helm/pulsetrace-ebpf/`                          |


---

## Why These Choices Matter Together

The tech stack is not a random collection — it forms a coherent architecture:

1. **Python everywhere the user touches** (SDKs, API, eval) → minimal friction for AI engineers.
2. **Go/Rust for the hot path** (collector) → performance where it matters.
3. **OTel as the wire protocol** → ecosystem interoperability.
4. **Redis Streams as the message bus** → lightweight, no-config pub/sub.
5. **TimescaleDB for storage** → time-series optimized, PostgreSQL compatible, familiar tooling.
6. **Local ML models for evaluation** → no data egress, no per-query cost, air-gap compatible.
7. **Docker Compose for deployment** → one command to run the entire stack.

---

**Next:** [03 — Architecture](03-architecture.md) — how these components connect and communicate.