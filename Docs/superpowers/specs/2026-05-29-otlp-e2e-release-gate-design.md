# OTLP E2E Release Gate Design

Date: 2026-05-29

## Goal

Close the remaining release-gate gap by validating a real ingestion path:

`OTLP HTTP producer -> Go collector -> Redis stream -> analyzer -> TimescaleDB -> API`

The existing `scripts/release_smoke.sh` proves that seeded database rows are visible through API-facing product surfaces. This new gate must prove that a trace can enter through the collector and become visible through the same API surfaces without direct database seeding.

## Non-Goals

- Do not replace `scripts/release_smoke.sh`; keep it as a fast seeded-data smoke check.
- Do not add Playwright, Cypress, or another browser automation framework in the first version.
- Do not require Tier 3 model downloads or external LLM calls.
- Do not require CI enablement in this pass.
- Do not test every dashboard tab; the first version validates backend data visibility through API endpoints used by the dashboard.

## Proposed Script

Create:

```bash
scripts/release_e2e_otlp.sh
```

The script should be Docker-dependent and intentionally slower than `release_smoke.sh`. It should print concise boundary-by-boundary status and exit non-zero at the first unrecovered failure.

## Service Topology

The script should start or verify these services:

- `timescaledb`
- `redis`
- `collector`
- `analyzer`
- `eval-engine`
- `api`

Use the existing Compose file:

```bash
docker compose --profile full -f infra/docker-compose.yml up -d timescaledb redis collector analyzer eval-engine api
```

Then apply migrations through:

```bash
bash scripts/apply_db_migrations.sh
```

## Synthetic Trace Producer

Emit a deterministic synthetic trace over OTLP HTTP to:

```text
http://127.0.0.1:4318/v1/traces
```

The producer can be embedded in the shell script as a small Python block that constructs OTLP JSON directly. Direct OTLP JSON is preferred for the first version because it avoids coupling the gate to SDK batching or exporter behavior.

The payload should include at least two spans with the same trace and session:

- planner `llm_call`
- worker `tool_call` or handoff-like span

Required attributes:

- `pt.session.id`
- `pt.agent.id`
- `pt.agent.name`
- `pt.agent.framework`
- token/cost attributes when useful for workflow aggregation

The script should generate and print:

- canonical UUID trace ID
- OTLP hex trace ID
- session UUID
- span IDs

## Boundary Assertions

Use polling with bounded timeouts. Each boundary should have a clear failure message.

### Collector

- `GET http://127.0.0.1:4318/health` returns `{"status":"ok"}`.
- `POST /v1/traces` returns JSON with `accepted >= 2`.

### Redis

Check that `pt:stream:spans` contains a message with the OTLP trace ID or canonical trace UUID after the collector receives the payload.

This can use:

```bash
docker compose -f infra/docker-compose.yml exec -T redis redis-cli XRANGE pt:stream:spans - + COUNT 20
```

### TimescaleDB

Poll until:

- `spans` has rows for the trace ID.
- `workflow_traces` has a row for the trace ID.
- `agent_graphs` has a row for the trace ID.

The analyzer is the component responsible for these writes.

### API

Use `X-API-Key: pulsetrace-local-dev` or the configured local key.

Poll until:

- `GET /api/v1/traces/{trace_id}` returns 200.
- `GET /api/v1/traces/{trace_id}/spans` returns at least two spans.
- `GET /api/v1/traces/{trace_id}/graph` returns nodes for the emitted agents.

### Eval

The first version should treat eval visibility as best-effort but bounded:

- If `evaluation_results` or `/api/v1/traces/{trace_id}/evaluations` receives rows, report pass.
- If eval rows do not appear before timeout, report a warning rather than failing the whole gate unless deterministic Tier 1 eval behavior is confirmed during implementation.

This prevents the first E2E gate from being blocked by model loading or eval pipeline timing.

## Timeouts and Diagnostics

Recommended defaults:

- Service health timeout: 60 seconds.
- Redis boundary timeout: 30 seconds.
- DB/API analyzer boundary timeout: 90 seconds.
- Eval best-effort timeout: 60 seconds.

On failure, print:

- compose service status;
- recent logs for the relevant service;
- trace/session IDs;
- the last HTTP response or SQL result observed.

## Documentation

Update `Docs/development/release-gate.md` to include:

```bash
bash scripts/release_e2e_otlp.sh
```

Document the difference between:

- `release_smoke.sh`: seeded DB smoke test.
- `release_e2e_otlp.sh`: real OTLP ingestion integration test.

## Acceptance Criteria

- The script starts or verifies the required Docker services.
- The script emits OTLP JSON to the collector and receives `accepted >= 2`.
- Redis contains the emitted trace data in `pt:stream:spans`.
- TimescaleDB contains `spans`, `workflow_traces`, and `agent_graphs` rows for the trace.
- API trace, spans, and graph endpoints return the emitted trace data.
- The script exits zero only when the required boundaries pass.
- Eval visibility is reported as pass or warning with evidence.
- Release-gate docs explain how and when to run the script.
