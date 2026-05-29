# PulseTrace Release Gate

This gate verifies the current release slice with local tests, Docker-backed migrations, dashboard checks, a product smoke pass, and an intentional model-backed Tier 2 eval run.

Run commands from the repository root unless a command changes directories.

## Prerequisites

- Docker with Compose support.
- `uv` for Python package environments.
- Node.js and npm for the dashboard.
- Hugging Face network access or a warm local model cache for the model-backed Tier 2 lane.

## API and Billing

```bash
uv run --project api pytest api/tests -q -m "not integration"
```

Check FastAPI lifecycle warnings as errors:

```bash
uv run --project api python -W error::DeprecationWarning -c "from api.main import create_app; create_app()"
```

## Migrations

```bash
docker compose -f infra/docker-compose.yml up -d timescaledb redis
bash scripts/apply_db_migrations.sh
PULSETRACE_DB_URL=postgresql+asyncpg://pulse:pulse@127.0.0.1:5433/pulsetrace \
  uv run --project api pytest api/tests/test_db.py -q -m integration
```

## Eval: Local and Offline

```bash
PULSETRACE_EVAL_TIER_MAX=1 \
PULSETRACE_RAG_USE_EMBEDDINGS=0 \
HF_HUB_OFFLINE=1 \
TRANSFORMERS_OFFLINE=1 \
  uv run --project api --with-editable ./eval pytest \
    eval/tests/test_tier1.py \
    eval/tests/test_rag.py \
    eval/tests/test_rag_integration.py \
    eval/tests/test_circuit_breaker.py \
    -q

HF_HUB_OFFLINE=1 \
TRANSFORMERS_OFFLINE=1 \
  uv run --project api --with-editable ./eval pytest \
    eval/tests/test_tier3.py \
    eval/tests/test_tier4.py \
    -q
```

## Eval: Model-Backed Tier 2

This lane intentionally loads Hugging Face sentence-transformer models. It can download models on first run and may fail if the network or Hugging Face is unavailable.

```bash
cd eval
perl -e 'alarm shift; exec @ARGV' 180 uv run pytest tests/test_tier2.py -q
```

If this command times out or cannot download models, treat that as an external release blocker and record the exact failure.

## Dashboard

```bash
cd dashboard
npm test
npm run build
```

## Product Smoke

```bash
bash scripts/release_smoke.sh
```

The smoke script starts/checks TimescaleDB and Redis, applies migrations, seeds representative workflow data, starts a temporary API on `127.0.0.1:18080` when needed, and verifies API-visible trace, graph, eval, billing, and health surfaces.

The smoke script uses seeded database data. It does not prove the full OTLP collector to dashboard ingestion path.

## OTLP E2E Ingestion

```bash
bash scripts/release_e2e_otlp.sh
```

This script starts the Docker-backed collector, Redis, analyzer, eval engine, API, and TimescaleDB services, emits a synthetic OTLP HTTP trace, and verifies the required ingestion path:

```text
OTLP HTTP -> collector -> Redis -> analyzer -> TimescaleDB -> API
```

Eval visibility is checked as best effort because local model startup can be slower or unavailable on fresh machines. Missing eval output is reported as a warning; collector, Redis, DB, graph, and API trace visibility failures fail the gate.

By default the script rebuilds the required collector, analyzer, and API images before running. For a fast rerun after changing only scripts/docs:

```bash
PULSETRACE_E2E_BUILD=0 bash scripts/release_e2e_otlp.sh
```
