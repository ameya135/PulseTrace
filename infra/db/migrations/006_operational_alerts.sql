-- Unified operational alerts (analyzer, eval, circuit breaker) for REST + WS parity
CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS operational_alerts (
    alert_id         UUID        NOT NULL,
    session_id       UUID,
    trace_id         UUID,
    alert_type       TEXT        NOT NULL,
    severity         TEXT        NOT NULL DEFAULT 'warning',
    message          TEXT,
    source           TEXT        NOT NULL,
    payload          JSONB       NOT NULL DEFAULT '{}',
    llm_free         BOOLEAN     NOT NULL DEFAULT TRUE,
    resolved         BOOLEAN     NOT NULL DEFAULT FALSE,
    "timestamp"      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (alert_id, "timestamp")
);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM timescaledb_information.hypertables
    WHERE hypertable_schema = 'public' AND hypertable_name = 'operational_alerts'
  ) THEN
    PERFORM create_hypertable('operational_alerts', 'timestamp');
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_operational_alerts_session    ON operational_alerts (session_id, "timestamp" DESC);
CREATE INDEX IF NOT EXISTS idx_operational_alerts_trace
    ON operational_alerts (trace_id, "timestamp" DESC);
CREATE INDEX IF NOT EXISTS idx_operational_alerts_type
    ON operational_alerts (alert_type, "timestamp" DESC);
