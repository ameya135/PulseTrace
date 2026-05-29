# Release Gate Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a repeatable release gate for PulseTrace that covers API lifecycle cleanup, stronger billing/auth/migration checks, bounded eval verification, dashboard verification, and a product smoke script.

**Architecture:** Keep the gate lightweight and repo-native. Use pytest for API/eval checks, Docker Compose for TimescaleDB/Redis, shell for release smoke orchestration, and existing dashboard npm scripts for frontend verification.

**Tech Stack:** FastAPI lifespan, pytest/pytest-asyncio, SQLAlchemy async integration tests, bash, curl, Docker Compose, npm/Vitest/Vite.

---

## File Structure

- Modify `api/main.py`: replace deprecated `app.on_event` handlers with a lifespan context manager.
- Modify `api/tests/test_billing.py`: add focused tests for checkout, Stripe webhook signature enforcement, Tier 4 quota rejection, and insecure auth behavior.
- Modify `api/tests/test_db.py`: verify migration-created schema beyond the basic `spans` table.
- Create `scripts/release_smoke.sh`: run the local smoke gate against Docker TimescaleDB/Redis plus the API.
- Create `Docs/development/release-gate.md`: document the exact release-gate command sequence and what is optional.

## Task 1: API Lifespan Cleanup

**Files:**
- Modify: `api/main.py`
- Test: `python -W error::DeprecationWarning -c "from api.main import create_app; create_app()"`

- [ ] **Step 1: Run the current deprecation check**

Run: `python -W error::DeprecationWarning -c "from api.main import create_app; create_app()"`

Expected before implementation: FAIL with FastAPI `on_event` deprecation warning.

- [ ] **Step 2: Replace `on_event` with lifespan**

In `api/main.py`, add `asynccontextmanager`, move AISPM policy loading into `_lifespan`, yield once, and close `stripe_client` after the yield.

- [ ] **Step 3: Verify the warning is gone**

Run: `python -W error::DeprecationWarning -c "from api.main import create_app; create_app()"`

Expected after implementation: exit 0.

## Task 2: Billing/Auth Release Tests

**Files:**
- Modify: `api/tests/test_billing.py`

- [ ] **Step 1: Add failing tests**

Add tests for:

- checkout endpoint returns a Stripe/mock checkout URL for an owner token;
- webhook rejects invalid signatures when `STRIPE_WEBHOOK_SECRET` is set;
- webhook accepts valid HMAC signatures when `STRIPE_WEBHOOK_SECRET` is set;
- `check_quota` returns `False` for `tier4_call` on the free plan;
- protected API middleware fails closed when no auth config exists;
- protected API middleware allows local insecure mode only when explicitly enabled.

- [ ] **Step 2: Run focused billing tests**

Run: `pytest api/tests/test_billing.py -q`

Expected before implementation: at least the new webhook signature tests fail if the client uses stale module-level environment values.

- [ ] **Step 3: Implement minimal fixes if needed**

If webhook behavior is stale, update `api/stripe_client.py` to read `STRIPE_WEBHOOK_SECRET` and `PULSETRACE_STRIPE_ALLOW_UNSIGNED_WEBHOOKS` dynamically inside `handle_webhook` and `_verify_signature`.

- [ ] **Step 4: Re-run focused billing tests**

Run: `pytest api/tests/test_billing.py -q`

Expected after implementation: all tests in the file pass.

## Task 3: Migration Schema Verification

**Files:**
- Modify: `api/tests/test_db.py`

- [ ] **Step 1: Add integration schema assertions**

Add an integration test that checks required tables exist:

`workflow_traces`, `spans`, `evaluation_results`, `users`, `workspaces`, `workspace_members`, `subscriptions`, `usage_events`, `jwt_token_blacklist`, `rate_limit_events`, and `tier4_cost_events`.

Add a second integration test that checks required columns exist on `usage_events`, `subscriptions`, and `tier4_cost_events`.

- [ ] **Step 2: Run the DB integration tests after migrations**

Run:

```bash
docker compose -f infra/docker-compose.yml up -d timescaledb redis
bash scripts/apply_db_migrations.sh
PULSETRACE_DB_URL=postgresql+asyncpg://pulse:pulse@127.0.0.1:5433/pulsetrace pytest api/tests/test_db.py -q -m integration
```

Expected after implementation: DB integration tests pass if migrations apply successfully.

## Task 4: Product Smoke Script

**Files:**
- Create: `scripts/release_smoke.sh`

- [ ] **Step 1: Write the smoke script**

Create a bash script that:

- checks Docker Compose services for TimescaleDB and Redis;
- applies migrations;
- generates trace/session UUIDs;
- calls `scripts/seed_workflow_trace_demo.sh`;
- starts a temporary local API on `127.0.0.1:18080` if nothing is listening there;
- calls `/api/v1/health`, `/api/v1/status`, `/api/v1/traces`, `/api/v1/traces/{id}`, `/api/v1/traces/{id}/spans`, `/api/v1/traces/{id}/graph`, `/api/v1/evaluations/summary`, `/api/v1/billing/pricing`, and `/api/v1/billing/usage`;
- sends `X-API-Key: pulsetrace-local-dev` for protected routes;
- exits non-zero on any failed check.

- [ ] **Step 2: Run the smoke script**

Run: `bash scripts/release_smoke.sh`

Expected after implementation: passes when Docker services and Python dependencies are available.

## Task 5: Release Gate Documentation

**Files:**
- Create: `Docs/development/release-gate.md`

- [ ] **Step 1: Document the gate**

Include exact commands for:

- API local tests;
- DB migration integration tests;
- eval offline/local tests;
- model-backed Tier 2 eval with a timeout wrapper;
- dashboard tests and build;
- release smoke script.

Make clear that the model-backed Tier 2 lane needs Hugging Face access or a warm cache.

## Task 6: Final Verification

**Files:**
- No new files.

- [ ] **Step 1: Run API tests**

Run: `pytest api/tests -q -m "not integration"`

- [ ] **Step 2: Run eval local tests**

Run:

```bash
PULSETRACE_EVAL_TIER_MAX=1 PULSETRACE_RAG_USE_EMBEDDINGS=0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 uv run --project api --with-editable ./eval pytest eval/tests/test_tier1.py eval/tests/test_rag.py eval/tests/test_rag_integration.py eval/tests/test_circuit_breaker.py -q
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 uv run --project api --with-editable ./eval pytest eval/tests/test_tier3.py eval/tests/test_tier4.py -q
```

- [ ] **Step 3: Run model-backed Tier 2 eval**

Run:

```bash
cd eval
perl -e 'alarm shift; exec @ARGV' 180 uv run pytest tests/test_tier2.py -q
```

- [ ] **Step 4: Run dashboard checks**

Run:

```bash
cd dashboard
npm test
npm run build
```

- [ ] **Step 5: Run product smoke**

Run: `bash scripts/release_smoke.sh`

- [ ] **Step 6: Report exact results**

Report pass/fail counts, any external blockers, and any release gaps that remain.
