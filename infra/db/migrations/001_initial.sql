-- TimescaleDB objects require the extension in this database (creates timescaledb_information.*).
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ─────────────────────────────────────────────────────────────────────────────
-- SPANS hypertable — base unit of tracing
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE spans (
    span_id          UUID        NOT NULL,
    trace_id         UUID        NOT NULL,
    parent_span_id   UUID,
    session_id       UUID        NOT NULL,
    agent_id         TEXT        NOT NULL,
    agent_name       TEXT        NOT NULL,
    agent_role       TEXT,
    framework        TEXT        NOT NULL,
    operation_type   TEXT        NOT NULL,
    start_time       TIMESTAMPTZ NOT NULL,
    end_time         TIMESTAMPTZ,
    duration_ms      FLOAT,
    input_tokens     INTEGER,
    output_tokens    INTEGER,
    model            TEXT,
    cost_usd         NUMERIC(12, 8),
    input_payload    JSONB,
    output_payload   JSONB,
    status           TEXT        NOT NULL DEFAULT 'ok',
    error_message    TEXT,
    otel_attributes  JSONB       NOT NULL DEFAULT '{}',
    PRIMARY KEY (span_id, start_time)
);
SELECT create_hypertable('spans', 'start_time');
CREATE INDEX ON spans (trace_id, start_time DESC);
CREATE INDEX ON spans (session_id, start_time DESC);
CREATE INDEX ON spans (agent_id, start_time DESC);
CREATE INDEX ON spans (status, start_time DESC) WHERE status != 'ok';

-- ─────────────────────────────────────────────────────────────────────────────
-- AGENT_EVENTS hypertable — agent lifecycle events
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE agent_events (
    event_id         UUID        NOT NULL,
    span_id          UUID        NOT NULL,
    trace_id         UUID        NOT NULL,
    session_id       UUID        NOT NULL,
    agent_id         TEXT        NOT NULL,
    event_type       TEXT        NOT NULL,
    timestamp        TIMESTAMPTZ NOT NULL,
    payload          JSONB       NOT NULL DEFAULT '{}',
    target_agent_id  TEXT,
    PRIMARY KEY (event_id, timestamp)
);
SELECT create_hypertable('agent_events', 'timestamp');
CREATE INDEX ON agent_events (trace_id, timestamp DESC);
CREATE INDEX ON agent_events (agent_id, event_type, timestamp DESC);

-- ─────────────────────────────────────────────────────────────────────────────
-- WORKFLOW_TRACES hypertable — aggregated per-trace summary
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE workflow_traces (
    trace_id             UUID        NOT NULL,
    session_id           UUID        NOT NULL,
    workflow_name        TEXT,
    start_time           TIMESTAMPTZ NOT NULL,
    end_time             TIMESTAMPTZ,
    duration_ms          FLOAT,
    total_cost_usd       NUMERIC(12, 6) NOT NULL DEFAULT 0,
    total_input_tokens   INTEGER     NOT NULL DEFAULT 0,
    total_output_tokens  INTEGER     NOT NULL DEFAULT 0,
    agent_count          INTEGER     NOT NULL DEFAULT 0,
    span_count           INTEGER     NOT NULL DEFAULT 0,
    status               TEXT        NOT NULL DEFAULT 'running',
    failure_mode         TEXT,
    evaluation_summary   JSONB,
    PRIMARY KEY (trace_id, start_time)
);
SELECT create_hypertable('workflow_traces', 'start_time');
CREATE INDEX ON workflow_traces (session_id, start_time DESC);
CREATE INDEX ON workflow_traces (failure_mode, start_time DESC)
    WHERE failure_mode IS NOT NULL;

-- ─────────────────────────────────────────────────────────────────────────────
-- EVALUATION_RESULTS hypertable — per-span evaluation output
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE evaluation_results (
    result_id        UUID        NOT NULL,
    span_id          UUID        NOT NULL,
    trace_id         UUID        NOT NULL,
    evaluation_type  TEXT        NOT NULL,
    tier_used        INTEGER     NOT NULL CHECK (tier_used IN (1, 2, 3)),
    score            FLOAT       NOT NULL CHECK (score BETWEEN 0 AND 1),
    confidence       FLOAT       NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    verdict          TEXT        NOT NULL CHECK (verdict IN ('pass','warn','fail','unknown')),
    details          JSONB       NOT NULL DEFAULT '{}',
    model_used       TEXT,
    latency_ms       FLOAT       NOT NULL DEFAULT 0,
    timestamp        TIMESTAMPTZ NOT NULL,
    llm_call_made    BOOLEAN     NOT NULL DEFAULT FALSE,
    PRIMARY KEY (result_id, timestamp)
);
SELECT create_hypertable('evaluation_results', 'timestamp');
CREATE INDEX ON evaluation_results (trace_id, evaluation_type, timestamp DESC);
CREATE INDEX ON evaluation_results (verdict, timestamp DESC) WHERE verdict != 'pass';

-- ─────────────────────────────────────────────────────────────────────────────
-- AGENT_GRAPHS — graph snapshots (not time-series)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE agent_graphs (
    graph_id      UUID        PRIMARY KEY,
    session_id    UUID        NOT NULL,
    trace_id      UUID        NOT NULL,
    nodes         JSONB       NOT NULL DEFAULT '[]',
    edges         JSONB       NOT NULL DEFAULT '[]',
    has_cycle     BOOLEAN     NOT NULL DEFAULT FALSE,
    cycle_paths   JSONB       NOT NULL DEFAULT '[]',
    last_updated  TIMESTAMPTZ NOT NULL
);
CREATE INDEX ON agent_graphs (session_id, last_updated DESC);
CREATE INDEX ON agent_graphs (trace_id);
CREATE INDEX ON agent_graphs (has_cycle) WHERE has_cycle = TRUE;

-- ─────────────────────────────────────────────────────────────────────────────
-- CIRCUIT_BREAKER_RULES — Phase 2
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE circuit_breaker_rules (
    rule_id        UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_name      TEXT        NOT NULL UNIQUE,
    description    TEXT,
    trigger_type   TEXT        NOT NULL,
    condition      JSONB       NOT NULL,
    action         TEXT        NOT NULL CHECK (action IN ('halt','pause_and_alert','reroute')),
    reroute_graph_id UUID,
    alert_channels JSONB       NOT NULL DEFAULT '[]',
    enabled        BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- CIRCUIT_BREAKER_EVENTS hypertable — Phase 2
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE circuit_breaker_events (
    event_id        UUID        NOT NULL DEFAULT gen_random_uuid(),
    rule_id         UUID        REFERENCES circuit_breaker_rules(rule_id),
    trace_id        UUID        NOT NULL,
    session_id      UUID        NOT NULL,
    triggered_at    TIMESTAMPTZ NOT NULL,
    action_taken    TEXT        NOT NULL,
    trigger_details JSONB       NOT NULL DEFAULT '{}',
    PRIMARY KEY (event_id, triggered_at)
);
SELECT create_hypertable('circuit_breaker_events', 'triggered_at');

-- ─────────────────────────────────────────────────────────────────────────────
-- RETENTION POLICIES (30-day default)
-- ─────────────────────────────────────────────────────────────────────────────
SELECT add_retention_policy('spans', INTERVAL '30 days');
SELECT add_retention_policy('agent_events', INTERVAL '30 days');
SELECT add_retention_policy('workflow_traces', INTERVAL '30 days');
SELECT add_retention_policy('evaluation_results', INTERVAL '30 days');
SELECT add_retention_policy('circuit_breaker_events', INTERVAL '30 days');
