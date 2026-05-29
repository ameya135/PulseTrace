# OTLP E2E Release Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Docker-backed script that proves synthetic OTLP spans flow through collector, Redis, analyzer, TimescaleDB, and API without DB seeding.

**Architecture:** Implement one repo-native bash script with embedded Python for OTLP JSON generation and API response assertions. Reuse existing Docker Compose services, migration script, Redis CLI, psql via the TimescaleDB container, and API endpoints.

**Tech Stack:** Bash, Docker Compose, curl, Python stdlib, Redis CLI, psql, existing Go collector, analyzer, eval engine, and FastAPI API.

---

## File Structure

- Create `scripts/release_e2e_otlp.sh`: orchestrates the full OTLP ingestion integration gate.
- Modify `Docs/development/release-gate.md`: documents when to run the new OTLP E2E gate and how it differs from seeded smoke.

## Task 1: Create Script Skeleton

**Files:**
- Create: `scripts/release_e2e_otlp.sh`

- [ ] **Step 1: Add bash strict mode and helpers**

Use `set -euo pipefail`. Add `log`, `fail`, `require_cmd`, `wait_for_http_ok`, `poll_until`, and diagnostics helpers.

- [ ] **Step 2: Add configuration variables**

Use defaults:

- `PULSETRACE_E2E_COLLECTOR_BASE=http://127.0.0.1:4318`
- `PULSETRACE_E2E_API_BASE=http://127.0.0.1:8000`
- `PULSETRACE_API_KEY=pulsetrace-local-dev`
- service timeout 60s, Redis timeout 30s, DB/API timeout 90s, eval timeout 60s.

## Task 2: Start Services and Apply Migrations

**Files:**
- Modify: `scripts/release_e2e_otlp.sh`

- [ ] **Step 1: Start required Compose services**

Run `docker compose --profile full -f infra/docker-compose.yml up -d timescaledb redis collector analyzer eval-engine api`.

- [ ] **Step 2: Apply migrations**

Run `bash scripts/apply_db_migrations.sh`.

- [ ] **Step 3: Wait for collector and API health**

Poll `/health` on collector and `/api/v1/health` on API.

## Task 3: Emit Synthetic OTLP Trace

**Files:**
- Modify: `scripts/release_e2e_otlp.sh`

- [ ] **Step 1: Generate IDs and payload**

Use embedded Python to generate canonical trace UUID, OTLP trace hex, session UUID, two 16-character span IDs, and an OTLP JSON file under `/tmp`.

- [ ] **Step 2: POST payload to collector**

POST to `http://127.0.0.1:4318/v1/traces` and assert `accepted >= 2`.

## Task 4: Assert Redis Boundary

**Files:**
- Modify: `scripts/release_e2e_otlp.sh`

- [ ] **Step 1: Poll Redis stream**

Use `docker compose -f infra/docker-compose.yml exec -T redis redis-cli XRANGE pt:stream:spans - + COUNT 100`.

- [ ] **Step 2: Match trace ID**

Assert the output contains the OTLP hex trace ID.

## Task 5: Assert TimescaleDB and API Boundaries

**Files:**
- Modify: `scripts/release_e2e_otlp.sh`

- [ ] **Step 1: Poll DB counts**

Use `psql` through the TimescaleDB container to poll:

- `spans` count for trace ID >= 2
- `workflow_traces` count for trace ID >= 1
- `agent_graphs` count for trace ID >= 1

- [ ] **Step 2: Poll API**

Assert:

- `/api/v1/traces/{trace_id}` returns 200
- `/api/v1/traces/{trace_id}/spans` length >= 2
- `/api/v1/traces/{trace_id}/graph` nodes length >= 2

## Task 6: Eval Best-Effort Report

**Files:**
- Modify: `scripts/release_e2e_otlp.sh`

- [ ] **Step 1: Poll eval briefly**

Poll `/api/v1/traces/{trace_id}/evaluations` for up to 60s.

- [ ] **Step 2: Report pass or warning**

If rows appear, log pass. If not, log warning and continue.

## Task 7: Documentation and Verification

**Files:**
- Modify: `Docs/development/release-gate.md`

- [ ] **Step 1: Add OTLP E2E section**

Document `bash scripts/release_e2e_otlp.sh` and distinguish it from `release_smoke.sh`.

- [ ] **Step 2: Make script executable**

Run `chmod +x scripts/release_e2e_otlp.sh`.

- [ ] **Step 3: Run the script**

Run `bash scripts/release_e2e_otlp.sh`.

Expected: required collector, Redis, DB, and API boundaries pass. Eval may pass or warn.
