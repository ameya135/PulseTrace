# PulseTrace Release Gate Harness Design

Date: 2026-05-28

## Goal

Make the remaining PulseTrace completion work measurable and repeatable. The release gate should prove that the current implementation slice is not only unit-tested, but also installable, migratable, locally verifiable, and smoke-tested through the visible product surfaces.

This spec targets the Option B scope: release-complete validation for the current product slice, including an intentional model-backed Tier 2 eval check.

## Non-Goals

- Do not build a full Playwright or Cypress E2E framework in this pass.
- Do not require live Stripe network calls.
- Do not require Tier 3 model downloads as part of the default release gate.
- Do not change unrelated docs or product copy.
- Do not make a release claim if the gate exposes an external blocker, such as unavailable Hugging Face downloads.

## Current Gaps

- API tests pass locally, but FastAPI `on_event` deprecation warnings remain in `api/main.py`.
- Migration verification is shallow and only checks basic DB reachability plus the `spans` table.
- Billing and Stripe tests are mostly mocked and do not sufficiently prove signature enforcement or quota fail-closed behavior.
- Eval tests mix deterministic/local paths with model-backed Hugging Face loading, which can hang without a bounded command.
- The project has no true end-to-end product harness from trace ingestion through dashboard.
- Existing dashboard coverage is component/unit level; product smoke validation must use the currently available dashboard tests/build and API checks.
- Fresh setup instructions exist, but there is no single documented release gate command sequence.

## Proposed Approach

Add a lightweight release gate that reuses existing tools and keeps the new surface area small:

- Python tests remain in `pytest`.
- Dashboard verification remains in `npm test` and `npm run build`.
- Services remain under `docker compose -f infra/docker-compose.yml`.
- Migrations continue through `scripts/apply_db_migrations.sh`.
- Product smoke uses a small script that starts or checks local services, applies migrations, creates representative data, and asserts API visibility.
- Model-backed eval is split into an explicit bounded command, separate from deterministic local eval tests.

This gives release-level evidence without committing the project to a heavier browser automation stack before the product surface is stable enough to justify it.

## Components

### API Lifecycle Cleanup

Replace `app.on_event("startup")` and `app.on_event("shutdown")` in `api/main.py` with a FastAPI lifespan context manager.

The lifespan must preserve current behavior:

- validate slim mode during app construction;
- refresh AISPM policies on startup;
- log and continue if startup policy loading fails because migrations are not available;
- close the shared Stripe HTTP client on shutdown.

### API and Billing Tests

Strengthen the API test suite around the areas that make the release gate meaningful:

- Stripe webhook signature handling must cover unsigned-dev behavior, invalid signatures, and valid signatures when a webhook secret is configured.
- Quota enforcement must reject over-limit usage for billable operations, including Tier 4 calls.
- Auth/dev-mode middleware behavior must remain fail-closed unless explicitly configured for insecure local development.
- Billing route tests must cover checkout/subscription behavior if those endpoints exist.

Tests should use existing local mocking patterns unless a live integration marker is already appropriate.

### Migration Verification

Extend live DB integration coverage to prove that migrations produce the schema required by current API and eval behavior. At minimum the integration check should verify tables or columns for:

- workflow traces and spans;
- evaluation results;
- billing customers, subscriptions, and usage events;
- auth/security artifacts added by the newest migration;
- Tier 4 cost persistence fields or tables.

The integration test should remain behind the existing `integration` marker and run only after `scripts/apply_db_migrations.sh` against Docker TimescaleDB.

### Eval Verification

Split eval verification into three lanes:

1. Deterministic local lane: Tier 1, RAG without embeddings, circuit breaker, mocked Tier 3, and Tier 4 fallback tests with offline flags.
2. Model-backed Tier 2 lane: run `eval/tests/test_tier2.py` intentionally with Hugging Face access or a pre-populated cache.
3. Failure-bounded lane: use a timeout wrapper for model-backed eval so a stalled model load records a clear blocker rather than hanging the release pass.

Code changes should prefer explicit configuration over hidden behavior. If a new timeout/cache flag is added, document it in the release gate instructions.

### Product Smoke Script

Add a small smoke script for local release validation. It should:

- require Docker services for TimescaleDB and Redis;
- apply migrations through the existing migration script;
- seed representative workflow trace data or use an existing ingest path if reliable enough;
- assert API health and core product visibility through HTTP requests;
- check that trace/session data is visible from API endpoints used by the dashboard;
- check evaluation and billing summary endpoints where local data or mocks allow deterministic assertions;
- print concise pass/fail output and exit non-zero on failure.

If the script uses DB seed data instead of OTLP ingestion, it must say so clearly in its output and documentation. Collector-to-dashboard E2E remains a follow-up until a stable harness exists.

### Dashboard Verification

The release gate should run:

- dashboard unit/component tests;
- TypeScript/Vite production build.

If the full stack is running and the Browser plugin can reach `http://localhost:3000`, perform a manual or scripted browser smoke pass to verify that the dashboard renders without blank screens. This is a release validation step, not a new committed Playwright suite.

### Fresh Setup Gate

Document the release gate sequence in a repo file near existing development documentation. The sequence must include:

- dependency installation for the packages not included in the root `uv` workspace;
- Docker service startup;
- migration application;
- API tests;
- eval local tests;
- model-backed Tier 2 eval check;
- dashboard tests/build;
- product smoke script.

The doc must distinguish required local checks from optional external checks that depend on model downloads or API keys.

## Verification Commands

The implementation plan should refine exact commands after code changes, but the intended gate is:

```bash
cd /Users/ameya/Documents/Projects/PulseTrace
pytest api/tests -q -m "not integration"
```

```bash
cd /Users/ameya/Documents/Projects/PulseTrace
docker compose -f infra/docker-compose.yml up -d timescaledb redis
bash scripts/apply_db_migrations.sh
PULSETRACE_DB_URL=postgresql+asyncpg://pulse:pulse@127.0.0.1:5433/pulsetrace pytest api/tests/test_db.py -q -m integration
```

```bash
cd /Users/ameya/Documents/Projects/PulseTrace/eval
PULSETRACE_EVAL_TIER_MAX=1 PULSETRACE_RAG_USE_EMBEDDINGS=0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 uv run pytest tests/test_tier1.py tests/test_rag.py tests/test_rag_integration.py tests/test_circuit_breaker.py -q
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 uv run pytest tests/test_tier3.py tests/test_tier4.py -q
PULSETRACE_EVAL_TIER_MAX=2 uv run pytest tests/test_tier2.py -q
```

```bash
cd /Users/ameya/Documents/Projects/PulseTrace/dashboard
npm test
npm run build
```

```bash
cd /Users/ameya/Documents/Projects/PulseTrace
bash scripts/release_smoke.sh
```

## Risks and Trade-Offs

- A seeded smoke script validates API and dashboard data visibility but does not prove collector-to-dashboard ingestion.
- Model-backed Tier 2 verification may fail due to network or Hugging Face availability; that should be reported as an external release blocker, not hidden by local mocks.
- Adding a full browser E2E framework now would improve confidence, but it would increase dependency and maintenance burden before the core release gate exists.
- Existing unrelated working-tree changes must not be reverted or mixed into the release gate work.

## Acceptance Criteria

- FastAPI API app creation emits no `on_event` deprecation warnings.
- API tests pass locally.
- Live DB migration integration tests verify current required schema.
- Eval local/offline suites pass.
- Model-backed Tier 2 eval is run with a bounded command and its result is reported.
- Dashboard tests and production build pass.
- Product smoke script exits zero when required services are healthy and seeded data is visible through API surfaces.
- Fresh setup/release gate documentation exists and matches the commands actually run.
- Any remaining gaps are explicitly reported with evidence instead of being called complete.
