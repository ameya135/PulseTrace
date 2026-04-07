# Deployment Guide — PulseTrace

PulseTrace is self-hosted and deployed with Docker Compose. All models are bundled — no external model API calls by default.

---

## Quick Start

```bash
git clone https://github.com/<org>/pulsetrace
cd pulsetrace

# Full stack: API, Dashboard, Analyzer, Eval Engine (Tier 1+2)
docker compose --profile full -f infra/docker-compose.yml up

# Slim stack: tracing only, no model containers (fastest boot)
docker compose --profile slim -f infra/docker-compose.yml up

# Add Tier 3 (DeBERTa NLI, ~350MB additional model):
docker compose --profile full --profile tier3 -f infra/docker-compose.yml up
```

Services start on:
- Dashboard: http://localhost:3000
- REST API: http://localhost:8000
- Swagger UI: http://localhost:8000/api/docs
- Span Collector HTTP: http://localhost:4318
- Span Collector gRPC: localhost:4317

---

## Compose Profiles

| Profile | Services Included | Use Case |
|---------|------------------|----------|
| `slim` | `timescaledb`, `redis`, `collector`, `api`, `dashboard` | Span collection + storage only; no eval |
| `full` | All of `slim` + `analyzer`, `eval-engine` (Tier 1–2) | Recommended for most deployments |
| `tier3` | Adds `eval-engine-tier3` (DeBERTa NLI + Flan-T5 fact-check) | Opt-in: higher accuracy, ~1.56GB models |

---

## Environment Variables

All variables can be set in `infra/.env` or passed as Docker environment variables. Copy `infra/.env.example` to start:

```bash
cp infra/.env.example infra/.env
```

### Database

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_DB_URL` | `postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace` | TimescaleDB async connection string. Change host/credentials for external DB. |

### Redis

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_REDIS_URL` | `redis://redis:6379/0` | Redis connection string. Supports redis:// and rediss:// (TLS). |

### Collector

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_GRPC_PORT` | `4317` | gRPC OTLP receiver port. |
| `PULSETRACE_HTTP_PORT` | `4318` | HTTP/JSON OTLP receiver port. Used by all PulseTrace SDKs. |

### API Server

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_API_PORT` | `8000` | FastAPI server port. |
| `PULSETRACE_API_KEY` | `changeme` | Enables API key middleware. All REST requests must include `X-API-Key: <value>`. **Change this before any production or network-exposed deployment.** |

### Dashboard

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_DASHBOARD_PORT` | `3000` | React dashboard port. *(planned — not yet implemented; port is currently set in `infra/docker-compose.yml` directly)* |

### Evaluation Engine

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_EVAL_TIER_MAX` | `2` | Maximum evaluation tier to use. `1` = deterministic only (<1ms). `2` = + embeddings (5–15ms). `3` = + NLI/fact-check (20–80ms). `4` = + LLM fallback (500ms–3s, opt-in). |
| `PULSETRACE_EVAL_TIER3_ENABLED` | `false` | Convenience flag to enable Tier 3 (NLI + fact-check). When `true`, effective tier max is at least 3. Equivalent to setting `PULSETRACE_EVAL_TIER_MAX=3`. |
| `PULSETRACE_EVAL_TIER4_ENABLED` | `false` | Convenience flag to enable Tier 4 (LLM fallback). When `true`, effective tier max is 4. Requires `PULSETRACE_EVAL_LLM_FALLBACK_KEY` to be set. |
| `PULSETRACE_EVAL_LLM_FALLBACK_KEY` | *(unset)* | API key for Tier 4 LLM fallback (required when `PULSETRACE_EVAL_TIER_MAX=4` or `PULSETRACE_EVAL_TIER4_ENABLED=true`). |
| `PULSETRACE_MODEL_BUNDLE_PATH` | `/opt/pulsetrace/models` | Path where model files are stored inside containers. Override to use a shared volume or custom bundle. *(planned — not yet implemented)* |
| `PULSETRACE_SLIM_MODE` | `false` | Exclude all model containers at runtime (overrides profile). Span collection still works. *(planned — not yet implemented)* |

### Data & Privacy

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_CAPTURE_PAYLOADS` | `false` | When `true`, the SDK stores `input_payload` and `output_payload` in spans. Off by default to avoid storing sensitive LLM inputs/outputs. |
| `PULSETRACE_REDACT_PAYLOADS` | `false` | When `true` (and `CAPTURE_PAYLOADS=true`), payload content is replaced with `{"redacted": true, "size_bytes": N}`. |
| `PULSETRACE_MAX_PAYLOAD_SIZE_KB` | `64` | Maximum payload size stored per span (KB). Payloads exceeding this are truncated. *(planned — not yet implemented)* |
| `PULSETRACE_RETENTION_DAYS` | `30` | TimescaleDB hypertable retention policy. Spans older than this are automatically dropped. *(planned — not yet implemented; configure retention directly in TimescaleDB)* |

### Observability

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_LOG_LEVEL` | `INFO` | Log level for all services: `DEBUG`, `INFO`, `WARN`, `ERROR`. |
| `PULSETRACE_OTEL_ENDPOINT` | `http://collector:4318` | OTLP exporter endpoint used by the SDK within Docker Compose. Override in app environment when running outside Compose. *(planned — not yet implemented; set endpoint via SDK constructor argument or `OTEL_EXPORTER_OTLP_ENDPOINT`)* |

---

## Production Deployment Checklist

### 1. Set a strong API key

```bash
# Generate a random key
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Add to `infra/.env`:
```
PULSETRACE_API_KEY=<generated-key>
```

### 2. Use external PostgreSQL / TimescaleDB

For production, use a managed TimescaleDB instance (e.g. Timescale Cloud, or self-managed):

```
PULSETRACE_DB_URL=postgresql+asyncpg://user:pass@your-db-host:5432/pulsetrace
```

### 3. Use external Redis

```
PULSETRACE_REDIS_URL=redis://your-redis-host:6379/0
```

Or with TLS (e.g. Redis Cloud, Upstash):
```
PULSETRACE_REDIS_URL=rediss://user:pass@your-redis-host:6380/0
```

### 4. Set data retention

> **Note:** `PULSETRACE_RETENTION_DAYS` is planned but not yet implemented. Configure TimescaleDB retention directly using a retention policy on the `spans` hypertable.

### 5. Configure payload capture

By default, no LLM input/output data is stored. Enable only if you need replay or debugging, and review your data handling policies first:

```
PULSETRACE_CAPTURE_PAYLOADS=true
PULSETRACE_REDACT_PAYLOADS=false   # or true to store size only
```

> **Note:** `PULSETRACE_MAX_PAYLOAD_SIZE_KB` is planned but not yet implemented.

### 6. Choose your eval tier

- **Tier 1 only** (`EVAL_TIER_MAX=1`): near-zero overhead, deterministic checks only. Good for high-throughput pipelines.
- **Tier 2** (`EVAL_TIER_MAX=2`): adds embedding similarity (all-MiniLM-L6-v2, 22MB). Recommended default.
- **Tier 3** (`--profile tier3`, `EVAL_TIER_MAX=3`): adds DeBERTa NLI + Flan-T5 fact-checking. Requires ~1.56GB model download on first boot.
- **Tier 4** (`EVAL_TIER_MAX=4`, `EVAL_LLM_FALLBACK_KEY=...`): opt-in LLM fallback for edge cases. Sends spans to your configured LLM provider.

### 7. Secure the dashboard

The dashboard is served on port 3000 with no authentication in Phase 1. Place it behind a reverse proxy (nginx, Caddy, Cloudflare Access) for production use.

---

## Docker Compose Override

Create `infra/docker-compose.override.yml` to customize without modifying the base file:

```yaml
services:
  api:
    environment:
      PULSETRACE_API_KEY: "my-secret-key"
      PULSETRACE_LOG_LEVEL: "debug"
  eval-engine:
    environment:
      PULSETRACE_EVAL_TIER_MAX: "2"
```

---

## Updating

```bash
git pull
docker compose --profile full -f infra/docker-compose.yml pull
docker compose --profile full -f infra/docker-compose.yml up --build -d
```

Database migrations run automatically on container start via the `docker-entrypoint-initdb.d` volume mount.

---

## Resource Requirements

| Profile | RAM | Disk | CPU |
|---------|-----|------|-----|
| `slim` | ~512MB | ~1GB | 1 core |
| `full` (Tier 1–2) | ~2GB | ~2GB (incl. models ~42MB) | 2 cores |
| `full + tier3` | ~4GB | ~4GB (incl. models ~1.56GB) | 4 cores |

Model files are downloaded on first boot and cached in the model bundle volume.

---

## Troubleshooting

**Collector not receiving spans**
- Verify the `endpoint` argument in your SDK exporter (e.g. `OTLPHTTPExporter(endpoint="http://localhost:4318")`) or the `OTEL_EXPORTER_OTLP_ENDPOINT` environment variable points to the correct host.
- Check collector logs: `docker compose logs collector`

**Dashboard shows no data**
- Confirm the API is running: `curl http://localhost:8000/api/v1/health`
- Check database connection: `docker compose logs api`

**Eval engine not scoring spans**
- Check `PULSETRACE_EVAL_TIER_MAX` — must be ≥ 1.
- For Tier 3, ensure `--profile tier3` is included and models have downloaded.
- Check logs: `docker compose logs eval-engine`

**Timescale data not retained after restart**
- Ensure the `pgdata` volume is not being recreated. Never use `docker compose down -v` in production.
