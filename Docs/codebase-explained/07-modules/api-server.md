# Module: FastAPI Server

**Directory:** `api/`
**Language:** Python 3.11+ (FastAPI + SQLAlchemy async)
**Entry Point:** `api/main.py`

---

## Purpose

The API server is the **data access and control plane**. It serves the React dashboard via REST endpoints and WebSocket connections, provides the management API for circuit breaker rules and billing, handles authentication/authorization, and bridges Redis Streams to real-time dashboard clients.

---

## Application Factory (`main.py`)

`create_app()` builds the FastAPI application:
1. Registers middleware: audit, API key auth, security headers, response time metrics.
2. Mounts all routers under `/api/v1/`.
3. Registers WebSocket endpoints.
4. On startup: validates slim mode constraints, refreshes the in-memory AISPM policy engine from the database.

---

## Authentication & Authorization

### Auth (`auth.py`)
Supports two auth mechanisms:
- **API Key** (`X-API-Key` header): Simple static key from `PULSETRACE_API_KEY` env var. Good for programmatic access and development. Role configurable via `PULSETRACE_API_KEY_ROLE`.
- **JWT** (Bearer token): Rich auth with user identity, workspace, role, and token blacklisting. JWT secret is validated at startup (must not be default or short).

`get_actor()` — unified dependency that tries API key first, then JWT. Returns a dict with `sub`, `role`, `workspace_id`, `auth_method`.

### RBAC (`rbac.py`)
Role hierarchy: `viewer` < `member` < `admin` < `owner`. `require_at_least(min_role)` returns a FastAPI dependency that enforces minimum role. Most read endpoints require `viewer`; most write endpoints require `member` or `admin`.

### Middleware (`middleware.py`)
- **`APIKeyMiddleware`**: First-line defense. Checks API key or JWT on every request (except an allowlist of public paths: health, register, login, pricing). If no auth is configured at all, returns 503 (fail-safe for production).
- **`AuditMiddleware`**: Logs HTTP method, path, actor, status code, and response time to the audit trail.
- **`SecurityHeadersMiddleware`**: Adds CSP, HSTS, X-Frame-Options, and other security headers.
- **`ResponseTimeMiddleware`**: Records request latency metrics.

---

## Core Routers

### Traces (`routers/traces.py`)
- `GET /traces` — Paginated trace listing with filters (session, status, time range).
- `GET /traces/{id}` — Single trace summary from `workflow_traces`.
- `GET /traces/{id}/spans` — All spans for a trace, ordered by start_time.
- `GET /traces/{id}/graph` — Agent graph snapshot (nodes, edges, cycles).
- `GET /traces/{id}/evaluations` — All evaluation results for a trace.
- `POST /ingest/spans` — Bulk span ingest (HTTP fallback for SDKs). Idempotent via `ON CONFLICT DO NOTHING`.

Supports optional ClickHouse reads for spans and evaluations when configured.

### Evaluations (`routers/evaluations.py`)
- `GET /evaluations/summary` — Aggregate statistics: total evaluations, pass/warn/fail counts, `llm_free_savings_pct` (percentage of evaluations that avoided LLM calls).
- `GET /evaluations` — Filtered listing by type, verdict, time range.
- `GET /evaluations/tier4/usage` — In-process Tier 4 LLM cost tracker data.

### Agents (`routers/agents.py`)
- `GET /agents` — List all observed agents with aggregate cost/span metrics.
- `GET /agents/{id}/history` — Cost and quality trend over time.
- `GET /agents/{id}/cost-breakdown` — Detailed per-model cost analysis.
- `GET /agents/{id}/routing-recommendation` — Suggests cheaper models that achieve comparable quality.
- `GET /agents/{id}/cost-predict` — Simple cost projection.

### Sessions (`routers/sessions.py`)
- `GET /sessions` — Session listing with derived status.
- `GET /sessions/{id}` — Session aggregate (total cost, span count, trace count).
- `GET /sessions/{id}/traces` — Traces within a session.

### Alerts (`routers/alerts.py`)
- `GET /alerts` — Paginated operational alerts with optional session filter.

### Circuit Breakers (`routers/circuit_breakers.py`)
- Full CRUD: `GET`, `POST`, `PUT`, `DELETE` for rules.
- `GET /circuit-breakers/events` — Trigger history.
- Audit logging on create/update/delete.

---

## Specialized Routers

### Billing (`routers/billing.py`)
User registration, login, JWT issuance, workspace management, Stripe checkout/webhook integration, subscription lifecycle, waitlist. Uses `get_current_user` (JWT-centric) rather than the general `get_actor`.

### AISPM (`routers/aispm.py`)
AI Security Posture Management endpoints: risk scoring, blast radius estimation, policy CRUD, and a combined dashboard endpoint. Maintains in-memory singletons for `RiskScorer`, `BlastRadiusEstimator`, and `PolicyEngine`. The policy engine is refreshed from the database on startup and after policy creation.

### KPI (`routers/kpi.py`)
Internal admin-only endpoint for product metrics (GitHub stars, placeholder for WAU/MRR).

### Context Events (`routers/context_events.py`)
Memory map data for shared state debugging: agent × context key matrix showing writes, reads, and misses.

### Analytics (`routers/analytics.py`)
Additional analytical endpoints (latency distributions, etc.).

---

## WebSocket Handlers (`websockets/handlers.py`)

Four WebSocket endpoints bridging Redis to dashboard clients:

- **`/ws/traces`** — Live stream of new workflow trace events via `XREAD` on `pt:stream:spans`.
- **`/ws/graph/{session_id}`** — Live agent graph updates by polling `pt:graph:{session_id}` every 500ms.
- **`/ws/alerts`** — Live circuit breaker alert feed via `XREAD` on `pt:stream:alerts`.
- **`/ws/evaluations`** — Live evaluation result stream via `XREAD` on `pt:stream:eval_results`.

Auth is enforced via query parameter or header (API key or Bearer token).

Design note: the graph endpoint uses **polling** (not streaming) because graph snapshots are cached as Redis keys, not stream entries. The 500ms polling interval provides near-real-time updates without stream overhead.

---

## Supporting Modules

### Pricing (`pricing.py`)
Static per-model token pricing table (USD per 1M tokens). `compute_cost()`, `get_cheaper_models()`, `CostOverrunSignal` dataclass for circuit breaker integration.

### Slim Mode (`slim_mode.py`)
Validates that external billing/telemetry configuration is not set when `PULSETRACE_SLIM_MODE=true`. Prevents accidental data egress in air-gapped deployments.

### Audit (`audit.py`)
In-memory ring buffer + optional NDJSON file for audit events. Not a durable enterprise audit store by default — designed for operational debugging.

### ClickHouse Reads (`ch_reads.py`)
Feature flag: when `PULSETRACE_READ_SPANS_FROM_CLICKHOUSE=true` or `PULSETRACE_STORAGE_MODE=clickhouse`, span and evaluation reads use ClickHouse instead of TimescaleDB.

---

## Where To Look

| File | Purpose |
|------|---------|
| `api/main.py` | App factory, middleware wiring, router registration |
| `api/auth.py` | API key + JWT auth, dependencies |
| `api/rbac.py` | Role hierarchy, `require_at_least` dependency |
| `api/middleware.py` | Auth gate, audit, security headers, metrics |
| `api/routers/traces.py` | Trace/span CRUD + ingest |
| `api/routers/evaluations.py` | Evaluation aggregates |
| `api/routers/agents.py` | Agent analytics + routing |
| `api/websockets/handlers.py` | WebSocket → Redis bridges |
| `api/pricing.py` | Model pricing table |
