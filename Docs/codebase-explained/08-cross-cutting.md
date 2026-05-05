# 08 — Cross-Cutting Concerns

This section covers concerns that span multiple modules: authentication, error handling, configuration, logging, testing, and data privacy.

---

## Authentication & Authorization

### How Auth Works End-to-End

PulseTrace supports a **zero-config → production** auth progression:

1. **Local development (default):** No auth configured. If `PULSETRACE_ALLOW_INSECURE_NO_AUTH=true` is set, all endpoints are accessible. This is the `docker compose` default.

2. **Basic production:** Set `PULSETRACE_API_KEY`. The middleware validates the `X-API-Key` header on every request. Role is configurable via `PULSETRACE_API_KEY_ROLE` (default: viewer).

3. **Full production:** Set `PULSETRACE_JWT_SECRET` for JWT-based auth. Register users via `POST /api/v1/billing/register`, login to get JWT, use Bearer token. Full RBAC: viewer, member, admin, owner.

4. **Fail-safe:** If the server starts with **neither** API key nor JWT secret and `PULSETRACE_ALLOW_INSECURE_NO_AUTH` is not set, all routes return **503**. This prevents accidentally running an unprotected instance in production.

### Auth Flow for Each Request Type

| Request Type | Auth Method | Where Enforced |
|---|---|---|
| REST API | `X-API-Key` header or `Authorization: Bearer <jwt>` | `api/middleware.py` (first gate) + `api/auth.py` (dependency) |
| WebSocket | `api_key` query param or `Authorization` header | `api/websockets/handlers.py` (`_ws_authorized`) |
| SDK → Collector | None (collector is behind network boundary) | Docker network isolation |

### Token Blacklisting
JWT tokens can be blacklisted (e.g., on logout or security incident). Blacklist state is managed in `api/utils/security.py`. The `get_current_user` dependency checks the blacklist on every request.

---

## Error Handling Strategy

### SDK Layer (User Application)
**Principle: never break the user's application.**
- The `BatchExporter` catches all export errors. First failure: log WARNING. Subsequent failures: log DEBUG. The user's agent continues executing regardless of export status.
- Queue overflow: oldest spans are dropped, not blocked. The `queue.Queue(maxsize=...)` in `BatchExporter` enforces this.
- `atexit` handler attempts to flush remaining spans on process exit.

### Collector Layer
**Principle: accept what you can, reject gracefully.**
- Malformed spans are dropped with structured error logging. The HTTP response includes `dropped` count and `reasons`.
- Body size limits (`PULSETRACE_MAX_BODY_BYTES`) prevent memory exhaustion from oversized payloads.
- Redis publish failures are retried with exponential backoff (Go collector) or logged and continued (placeholder).

### Analyzer & Eval Engine
**Principle: resilient consumers with reconnection.**
- Redis connection failures trigger automatic reconnection with backoff (`eval/main.py` wraps the consumer loop in try/except with retry).
- Individual span processing failures are logged and skipped — one bad span doesn't stop the pipeline.
- Database write failures are logged. The `ON CONFLICT DO NOTHING` pattern handles duplicate writes idempotently.

### API Server
**Principle: structured errors with proper HTTP status codes.**
- FastAPI's exception handling returns Pydantic validation errors as 422.
- Auth failures return 401 (unauthorized) or 403 (forbidden).
- Database errors return 500 with generic message (no internal details exposed).
- Slim mode violations return 400 with explanation.

---

## Configuration Management

### Environment Variables
PulseTrace is configured entirely through environment variables. There are no config files to manage (except the optional `pulsetrace.config.yaml` for Go collector plugins).

Key variable categories:

| Category | Variables | Example |
|---|---|---|
| Database | `PULSETRACE_DB_URL` | `postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace` |
| Redis | `PULSETRACE_REDIS_URL` | `redis://redis:6379/0` |
| Evaluation | `PULSETRACE_EVAL_TIER_MAX` | `2` (default) |
| Auth | `PULSETRACE_API_KEY`, `PULSETRACE_JWT_SECRET` | — |
| Privacy | `PULSETRACE_REDACT_PAYLOADS`, `PULSETRACE_CAPTURE_PAYLOADS` | `false` (default) |
| Deployment | `PULSETRACE_SLIM_MODE`, `PULSETRACE_RETENTION_DAYS` | `false`, `30` |
| ClickHouse | `PULSETRACE_CLICKHOUSE_URL`, `PULSETRACE_STORAGE_MODE` | — |
| Tier 4 | `PULSETRACE_EVAL_LLM_FALLBACK_KEY` | — |

### Docker Compose Profiles
The `docker-compose.yml` uses profiles to control which services start:
- **`core`**: TimescaleDB + Redis + collectors (minimal data plane)
- **`full`**: core + API + dashboard + analyzer + eval
- **`slim`**: full minus model containers (tracing only)
- **`tier3`**: adds Tier 3 NLI model container
- **`clickhouse`**: adds ClickHouse for analytics
- **`rust`**: uses Rust collector instead of Go

---

## Logging

### Structured Logging
The API middleware uses a `StructuredLogger` (`api/utils/observability.py`) that logs request context (method, path, duration, status code, actor) as structured key-value pairs. This enables log aggregation and querying in production.

### Log Levels
Controlled by `PULSETRACE_LOG_LEVEL` (default: `info`):
- `debug`: Includes span export retry details, Redis message content, eval pipeline decisions.
- `info`: Normal operational events (startup, connections, flushes).
- `warn`: Recoverable errors (export failures, ClickHouse unavailable).
- `error`: Unrecoverable errors (database connection failure, invalid configuration).

### Audit Trail
`api/audit.py` maintains a separate audit trail for security-relevant events (authentication, authorization, circuit breaker rule changes). In-memory ring buffer (`PULSETRACE_AUDIT_MAX_EVENTS`) plus optional NDJSON file append.

---

## Data Privacy & Redaction

### Payload Capture Control
Three levels of payload handling:

1. **No capture (default):** `PULSETRACE_CAPTURE_PAYLOADS=false`. Span payloads are not captured. Token counts and cost are still computed from the LLM response (pre-capture).

2. **Capture with redaction:** `PULSETRACE_CAPTURE_PAYLOADS=true` + `PULSETRACE_REDACT_PAYLOADS=true`. Payloads are captured but replaced with `{"redacted": true, "size_bytes": N}` before storage.

3. **Full capture:** `PULSETRACE_CAPTURE_PAYLOADS=true`. Payloads stored as-is (suitable for development/debugging, not recommended for production with regulated data).

### Context Tracker Redaction
`ContextTracker` (`pulsetrace-core/context_tracker.py`) provides additional redaction for shared state:
- **Regex patterns**: Redact values matching patterns (e.g., API keys, SSNs).
- **Key-based redaction**: Redact specific context keys by name.
- **Custom callback**: User-provided `redact_callback` for application-specific logic.
- **Size limits**: Large values are truncated with a hash and size indicator.

### Eval Audit Trail
Every `EvaluationResult` row has `llm_call_made` set to `FALSE` (non-nullable). This provides an auditable record that all evaluations were performed locally — critical for air-gapped deployments and compliance.

---

## Testing Strategy

### Unit Tests
Each module has a `tests/` directory with pytest tests:
- SDKs: Test span creation, export, context propagation, hook behavior.
- Analyzer: Test each algorithm (DFS, BFS, SHA-256, FSM) in isolation.
- Eval: Test each tier's evaluator with synthetic spans.
- API: Test endpoints with FastAPI's `TestClient` and mocked database sessions (`api/tests/conftest.py`).
- Storage: Test ClickHouse adapter and dual writer with mock clients.

### Test Configuration
`pytest-asyncio` for async test support. `conftest.py` in `api/tests/` provides shared fixtures: mock database sessions, test client, and dependency overrides.

### Pre-commit Hooks
`.pre-commit-config.yaml` runs Ruff (lint + format) on every commit. Prevents style violations from reaching CI.

### CI Pipeline
GitHub Actions (`.github/workflows/ci.yml`) runs:
1. Ruff linting
2. mypy type checking
3. pytest across all modules

---

## Observability of PulseTrace Itself

### Prometheus Metrics
The collector exposes `/metrics` in Prometheus format: spans received, spans dropped, batch flush latency, Redis publish latency.

The API server's `ResponseTimeMiddleware` records per-endpoint latency histograms.

### Health Endpoints
- Collector: `/health` (liveness check)
- API: `GET /api/v1/health` (liveness + readiness, checks DB and Redis connectivity)
- API: `GET /api/v1/status` (eval engine status, model bundle version)

### Anonymous Telemetry
`pulsetrace-core/telemetry.py` sends an optional weekly ping with hashed installation ID, version, eval tier, and framework SDK list. No trace data, no payloads. Disabled via `PULSETRACE_TELEMETRY_ENABLED=false`.

---

**Next:** [09 — Infrastructure & Deployment](09-infrastructure.md)
