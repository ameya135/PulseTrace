-- Idempotent remainder of 001_initial.sql when `spans` already exists but later objects
-- were never created (partial init / failed migration).
-- Hypertables require PRIMARY KEY to include the partition time column (TimescaleDB).
-- create_hypertable(..., if_not_exists =>) is not portable; we guard via timescaledb_information.

CREATE EXTENSION IF NOT EXISTS timescaledb;

-- Legacy partial migrations may have FKs to spans(span_id); those block changing spans' PK.
DO $$
BEGIN
  IF to_regclass('public.evaluation_results') IS NOT NULL THEN
    ALTER TABLE public.evaluation_results DROP CONSTRAINT IF EXISTS evaluation_results_span_id_fkey;
  END IF;
END $$;
DO $$
BEGIN
  IF to_regclass('public.agent_events') IS NOT NULL THEN
    ALTER TABLE public.agent_events DROP CONSTRAINT IF EXISTS agent_events_span_id_fkey;
  END IF;
END $$;

-- Drop broken agent_events (wrong PK) *before* altering spans — the FK above depends on spans_pkey.
DO $$
BEGIN
  IF to_regclass('public.agent_events') IS NOT NULL
     AND NOT EXISTS (
       SELECT 1 FROM timescaledb_information.hypertables
       WHERE hypertable_schema = 'public' AND hypertable_name = 'agent_events'
     ) THEN
    EXECUTE 'DROP TABLE public.agent_events CASCADE';
  END IF;
END $$;

-- If `spans` exists as a plain table with only span_id as PK, convert for Timescale hypertable rules.
DO $$
BEGIN
  IF to_regclass('public.spans') IS NOT NULL
     AND NOT EXISTS (
       SELECT 1 FROM timescaledb_information.hypertables
       WHERE hypertable_schema = 'public' AND hypertable_name = 'spans'
     ) THEN
    ALTER TABLE public.spans DROP CONSTRAINT IF EXISTS spans_pkey;
    ALTER TABLE public.spans ADD PRIMARY KEY (span_id, start_time);
    PERFORM create_hypertable('spans', 'start_time');
  END IF;
END $$;

-- ─── AGENT_EVENTS ───
CREATE TABLE IF NOT EXISTS agent_events (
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
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM timescaledb_information.hypertables
    WHERE hypertable_schema = 'public' AND hypertable_name = 'agent_events'
  ) THEN
    PERFORM create_hypertable('agent_events', 'timestamp');
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_agent_events_trace_ts ON agent_events (trace_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_agent_events_agent_evt_ts ON agent_events (agent_id, event_type, timestamp DESC);

-- ─── WORKFLOW_TRACES ───
CREATE TABLE IF NOT EXISTS workflow_traces (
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
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM timescaledb_information.hypertables
    WHERE hypertable_schema = 'public' AND hypertable_name = 'workflow_traces'
  ) THEN
    PERFORM create_hypertable('workflow_traces', 'start_time');
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_workflow_traces_session_ts ON workflow_traces (session_id, start_time DESC);
CREATE INDEX IF NOT EXISTS idx_workflow_traces_failure_ts ON workflow_traces (failure_mode, start_time DESC)
    WHERE failure_mode IS NOT NULL;

-- ─── EVALUATION_RESULTS ───
CREATE TABLE IF NOT EXISTS evaluation_results (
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
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM timescaledb_information.hypertables
    WHERE hypertable_schema = 'public' AND hypertable_name = 'evaluation_results'
  ) THEN
    PERFORM create_hypertable('evaluation_results', 'timestamp');
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_eval_results_trace ON evaluation_results (trace_id, evaluation_type, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_eval_results_verdict ON evaluation_results (verdict, timestamp DESC) WHERE verdict != 'pass';

-- ─── AGENT_GRAPHS ───
CREATE TABLE IF NOT EXISTS agent_graphs (
    graph_id      UUID        PRIMARY KEY,
    session_id    UUID        NOT NULL,
    trace_id      UUID        NOT NULL,
    nodes         JSONB       NOT NULL DEFAULT '[]',
    edges         JSONB       NOT NULL DEFAULT '[]',
    has_cycle     BOOLEAN     NOT NULL DEFAULT FALSE,
    cycle_paths   JSONB       NOT NULL DEFAULT '[]',
    last_updated  TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_graphs_session ON agent_graphs (session_id, last_updated DESC);
CREATE INDEX IF NOT EXISTS idx_agent_graphs_trace ON agent_graphs (trace_id);
CREATE INDEX IF NOT EXISTS idx_agent_graphs_cycle ON agent_graphs (has_cycle) WHERE has_cycle = TRUE;

-- ─── CIRCUIT BREAKERS ───
CREATE TABLE IF NOT EXISTS circuit_breaker_rules (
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

CREATE TABLE IF NOT EXISTS circuit_breaker_events (
    event_id        UUID        NOT NULL DEFAULT gen_random_uuid(),
    rule_id         UUID        REFERENCES circuit_breaker_rules(rule_id),
    trace_id        UUID        NOT NULL,
    session_id      UUID        NOT NULL,
    triggered_at    TIMESTAMPTZ NOT NULL,
    action_taken    TEXT        NOT NULL,
    trigger_details JSONB       NOT NULL DEFAULT '{}',
    PRIMARY KEY (event_id, triggered_at)
);
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM timescaledb_information.hypertables
    WHERE hypertable_schema = 'public' AND hypertable_name = 'circuit_breaker_events'
  ) THEN
    PERFORM create_hypertable('circuit_breaker_events', 'triggered_at');
  END IF;
END $$;

-- ─── RETENTION (same two-arg form as 001_initial.sql) ───
SELECT add_retention_policy('spans', INTERVAL '30 days');
SELECT add_retention_policy('agent_events', INTERVAL '30 days');
SELECT add_retention_policy('workflow_traces', INTERVAL '30 days');
SELECT add_retention_policy('evaluation_results', INTERVAL '30 days');
SELECT add_retention_policy('circuit_breaker_events', INTERVAL '30 days');
