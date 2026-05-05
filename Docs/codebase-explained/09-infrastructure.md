# 09 — Infrastructure & Deployment

This section covers how PulseTrace is packaged, deployed, and operated.

---

## Docker Compose Architecture

The entire stack is defined in `infra/docker-compose.yml`. Services are organized into profiles for flexible deployment:

### Core Services (Always Running)

| Service | Image | Port | Purpose |
|---|---|---|---|
| `timescaledb` | `timescale/timescaledb:latest-pg16` | 5433 (host) → 5432 | Primary data store |
| `redis` | `redis:7-alpine` | 6379 | Message bus + cache |

### Profile: `full` (Typical Development/Production)

| Service | Port | Purpose |
|---|---|---|
| `collector-go` | 4317, 4318 | OTLP span ingestion (gRPC + HTTP) |
| `analyzer` | internal | Graph analysis, span persistence |
| `eval-engine` | internal | Tiered evaluation pipeline |
| `api` | 8000 | REST + WebSocket server |
| `dashboard` | 3000 | React SPA (nginx) |

### Optional Profiles

| Profile | Services Added | When to Use |
|---|---|---|
| `slim` | Same as `full` minus model containers | Tracing only, no evaluation |
| `tier3` | `eval-engine-tier3` (DeBERTa + MiniCheck, ~1.1GB) | NLI + fact-checking evaluation |
| `clickhouse` | ClickHouse server + init | High-volume analytics backend |
| `rust` | Rust collector (replaces Go) | Performance testing |

### Service Dependencies

```
timescaledb  ←─── api, analyzer (health-checked)
redis        ←─── collector, analyzer, eval-engine, api (health-checked)
collector    ←─── (external: user SDKs)
analyzer     ←─── timescaledb, redis
eval-engine  ←─── timescaledb, redis
api          ←─── timescaledb, redis
dashboard    ←─── api
```

Health checks ensure services only start when their dependencies are ready. TimescaleDB runs `pg_isready`; Redis runs `redis-cli ping`.

### Database Migrations
SQL migration files in `infra/db/migrations/` are volume-mounted into the TimescaleDB container and executed on first startup via the entrypoint script. The `scripts/apply_db_migrations.sh` script handles running migrations against a running database.

### Network
All services share a Docker bridge network (`pulsetrace-network`). The collector is the only service exposed to external traffic (ports 4317, 4318). The API and dashboard are exposed on their respective ports. Internal services (analyzer, eval engine) are not port-mapped.

---

## Deployment Modes

### 1. Local Development
```bash
docker compose --profile full -f infra/docker-compose.yml up
```
Starts everything. Dashboard at http://localhost:3000, API at http://localhost:8000, collector at http://localhost:4318. No auth by default.

### 2. Production (Self-Hosted)
Same Docker Compose with production configuration:
- Set `PULSETRACE_API_KEY` or `PULSETRACE_JWT_SECRET` for auth.
- Set `PULSETRACE_REDACT_PAYLOADS=true` for privacy.
- Set `PULSETRACE_RETENTION_DAYS` based on storage capacity.
- Consider `--profile tier3` for NLI evaluation.
- Mount persistent volumes for `timescaledb` and `redis` data.

### 3. Air-Gapped Deployment
PulseTrace is designed for complete offline operation:
- All ML models are bundled inside container images. No Hugging Face Hub calls, no model downloads at startup.
- No external API calls by default. The only outbound traffic is webhook notifications (explicitly configured).
- Anonymous telemetry is opt-in and can be disabled.
- The `PULSETRACE_SLIM_MODE` flag blocks external billing/telemetry configuration.

Deploy by pulling Docker images to a private registry and running `docker compose up` without internet access.

### 4. Slim Mode
For teams that only want tracing without evaluation:
```bash
docker compose --profile slim -f infra/docker-compose.yml up
```
Excludes all model containers. The eval engine runs but only Tier 1 deterministic checks are active. No ML models loaded.

---

## Dockerfiles

Each service has its own Dockerfile:

| Service | Dockerfile | Base Image | Notable |
|---|---|---|---|
| Collector (Go) | `collector/go/Dockerfile` | Multi-stage Go build | Static binary, scratch final |
| Collector (Rust) | `collector/rust/Dockerfile` | Multi-stage Rust build | cargo-chef for dependency caching |
| Collector (Python) | `collector/placeholder/Dockerfile` | python:3.11-slim | FastAPI + uvicorn |
| Analyzer | `analyzer/Dockerfile` | python:3.11-slim | uv install |
| Eval Engine | `eval/Dockerfile` | python:3.11-slim | Tier 1+2 models bundled |
| Eval Engine Tier 3 | `eval/Dockerfile.tier3` | python:3.11-slim | Full model bundle (~1.5GB) |
| API | `api/Dockerfile` | python:3.11-slim | FastAPI + uvicorn |
| Dashboard | `dashboard/Dockerfile` | Multi-stage: node build → nginx | Vite build, nginx serves static |
| eBPF Sidecar | `ebpf/Dockerfile` | Ubuntu + BPF tools | Privileged container |

---

## CI/CD Pipelines

### `.github/workflows/ci.yml`
Runs on every push and PR:
1. **Lint**: Ruff (Python), ESLint (TypeScript)
2. **Type Check**: mypy (strict mode)
3. **Test**: pytest across all Python packages

### `.github/workflows/docs.yml`
Generates and deploys documentation.

### `.github/workflows/publish.yml`
Publishes SDK packages to PyPI on tagged releases.

---

## Kubernetes Deployment (eBPF Only)

The eBPF sidecar has a Helm chart at `ebpf/helm/pulsetrace-ebpf/`:
- **`Chart.yaml`**: Chart metadata and version.
- **`values.yaml`**: Configurable: Redis URL, log level, eBPF enabled flag.
- **`templates/daemonset.yaml`**: DaemonSet ensuring one sidecar per node. Privileged security context, host PID namespace access.
- **`templates/configmap.yaml`**: Configuration injected as environment variables.

The rest of PulseTrace doesn't require Kubernetes — Docker Compose is the primary deployment method.

---

## Makefile (`infra/Makefile`)

Common operational tasks:
- Database migration management
- Service start/stop/restart
- Log viewing
- Health checks

---

**Next:** [10 — Development Guide](10-development-guide.md)
