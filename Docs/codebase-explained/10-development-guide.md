# 10 — Development Guide

This section covers how to set up a development environment, run services, execute tests, and contribute to PulseTrace.

---

## Prerequisites

- **Python 3.11+** with `uv` package manager
- **Go 1.21+** (for Go collector development)
- **Rust** (for Rust collector development, optional)
- **Node.js 18+** with npm (for dashboard development)
- **Docker + Docker Compose** (for running the full stack)

---

## Project Structure

```
PulseTrace/
├── sdks/                        # Python instrumentation SDKs
│   ├── pulsetrace-core/         # Base SDK (models, exporter, tracer)
│   ├── pulsetrace-langgraph/    # LangGraph integration
│   ├── pulsetrace-autogen/      # AutoGen integration
│   ├── pulsetrace-crewai/       # CrewAI integration
│   ├── pulsetrace-openai-agents/# OpenAI Agents SDK integration
│   └── pulsetrace-mcp-server/   # MCP server-side tracing
├── collector/                   # Span collector (3 implementations)
│   ├── go/                      # Production Go collector
│   ├── rust/                    # Optional Rust collector
│   └── placeholder/             # Python placeholder collector
├── analyzer/                    # Agent graph analyzer service
├── eval/                        # Tiered evaluation engine
│   ├── tier1/                   # Deterministic evaluators
│   ├── tier2/                   # Embedding evaluators
│   ├── tier3/                   # NLI + fact-checking
│   ├── tier4/                   # LLM fallback
│   ├── rag/                     # RAG faithfulness pipeline
│   └── circuit_breaker_engine.py
├── api/                         # FastAPI REST + WebSocket server
│   ├── routers/                 # API route handlers
│   ├── websockets/              # WebSocket handlers
│   ├── models/                  # API-specific Pydantic models
│   └── utils/                   # Shared utilities
├── dashboard/                   # React + TypeScript SPA
│   ├── src/views/               # Dashboard views (10 pages)
│   ├── src/api/                 # REST + WebSocket clients
│   └── src/plugins/             # Extension slot registry
├── storage/                     # ClickHouse adapter + dual writer
├── aispm/                       # AI security posture management
├── ebpf/                        # eBPF kernel sidecar + correlator
├── infra/                       # Docker Compose + DB migrations
│   ├── docker-compose.yml
│   └── db/migrations/
├── agent_tests/                 # Integration tests with real agents
├── Docs/                        # Project documentation
├── scripts/                     # Operational scripts
└── pyproject.toml               # uv workspace root
```

---

## Setting Up for Development

### 1. Clone and Install Python Dependencies
```bash
git clone <repo-url>
cd PulseTrace
uv sync  # installs all workspace packages
```

### 2. Start Infrastructure
```bash
docker compose -f infra/docker-compose.yml up timescaledb redis
```
This starts only the database and Redis. Port 5433 for Postgres, 6379 for Redis.

### 3. Run Database Migrations
```bash
./scripts/apply_db_migrations.sh
```

### 4. Run the API Server Locally
```bash
source .venv/bin/activate.fish   # fish shell
# or: source .venv/bin/activate  # bash/zsh

uvicorn api.main:app --reload --port 8000
```

### 5. Run the Dashboard
```bash
cd dashboard
npm install
npm run dev  # Vite dev server at http://localhost:5173
```

### 6. Run the Analyzer
```bash
python -m analyzer.main
```

### 7. Run the Eval Engine
```bash
python -m eval.main
```

---

## Running Tests

### Python Tests (All Modules)
```bash
uv run pytest
```

### Specific Module
```bash
uv run pytest analyzer/tests/
uv run pytest eval/tests/
uv run pytest api/tests/
uv run pytest sdks/pulsetrace-core/tests/
```

### Go Collector Tests
```bash
cd collector/go
go test ./...
```

### Dashboard Tests
```bash
cd dashboard
npm test
```

---

## Code Quality Tools

### Ruff (Lint + Format)
```bash
uv run ruff check .     # lint
uv run ruff format .    # format
```

Configuration is in `pyproject.toml` under `[tool.ruff]`. Notable settings:
- `target-version = "py311"`
- `line-length = 100`
- Security lint rules enabled (`S` = bandit)
- Per-file ignores for SQL construction in routers (validated as safe)

### mypy (Type Checking)
```bash
uv run mypy .
```

Configured in `pyproject.toml` under `[tool.mypy]`:
- `strict = true`
- `disallow_untyped_defs = true`
- `ignore_missing_imports = true` (for optional dependencies)

### Pre-commit Hooks
```bash
pre-commit install      # one-time setup
pre-commit run --all    # manual run
```

---

## Agent Tests (`agent_tests/`)

Integration tests that run real multi-agent workflows with PulseTrace instrumentation:

- **`hierarchical_content_team.py`**: Hierarchical agent team with supervisor, researcher, writer, and editor agents.
- **`swarm_customer_support.py`**: Swarm-style customer support with handoffs between triage, billing, and technical agents.
- **`supervisor_research_math.py`**: Supervisor-directed research and math agents.
- **`instrumentation.py`**: Shared PulseTrace instrumentation setup for all test scenarios.
- **`config.py`**: Test configuration (API keys, endpoints, agent definitions).
- **`run_all.py`**: Runs all agent test scenarios sequentially.

These tests require a running PulseTrace stack and valid LLM API keys.

---

## Common Development Tasks

### Adding a New API Endpoint
1. Create a new router file in `api/routers/` or add to an existing one.
2. Register the router in `api/main.py` `create_app()`.
3. Add RBAC dependency: `Depends(require_at_least("viewer"))`.
4. Add tests in `api/tests/`.

### Adding a New Dashboard View
1. Create a new view component in `dashboard/src/views/`.
2. Add the tab entry to `TABS` in `dashboard/src/App.tsx`.
3. Add API calls to `dashboard/src/api/client.ts`.

### Adding a New Evaluation Tier
1. Create the evaluator class in the appropriate `eval/tier*/` directory.
2. Wire it into `eval/pipeline.py` `EvalPipeline.evaluate()` at the correct escalation point.
3. Add tests in `eval/tests/`.

### Adding a New Framework SDK
1. Create a new package in `sdks/pulsetrace-<framework>/`.
2. Implement a tracer class with the `SpanEmitter` pattern (start/end/message/tool hooks).
3. Add to `pyproject.toml` workspace members.
4. Add quickstart doc in `Docs/quickstart/`.

---

## Environment Variables Quick Reference

See `infra/.env.example` for the full list. Key development variables:

```bash
PULSETRACE_DB_URL=postgresql+asyncpg://pulse:pulse@localhost:5433/pulsetrace
PULSETRACE_REDIS_URL=redis://localhost:6379/0
PULSETRACE_EVAL_TIER_MAX=2
PULSETRACE_ALLOW_INSECURE_NO_AUTH=true
PULSETRACE_CAPTURE_PAYLOADS=true
PULSETRACE_LOG_LEVEL=debug
```

---

**Next:** [11 — Glossary](11-glossary.md)
