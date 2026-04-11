-- Context shared-state events (Phase 3.1b)
CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS context_events (
    event_id         UUID        NOT NULL,
    span_id          UUID        NOT NULL,
    event_type       TEXT        NOT NULL CHECK (event_type IN ('context_write', 'context_read', 'context_miss')),
    context_key      TEXT        NOT NULL,
    agent_id         TEXT        NOT NULL,
    timestamp        TIMESTAMPTZ NOT NULL,
    value_hash       TEXT,
    value_preview    TEXT,
    value_size_bytes INTEGER     NOT NULL DEFAULT 0,
    found            BOOLEAN     NOT NULL DEFAULT TRUE,
    PRIMARY KEY (event_id, timestamp)
);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM timescaledb_information.hypertables
    WHERE hypertable_schema = 'public' AND hypertable_name = 'context_events'
  ) THEN
    PERFORM create_hypertable('context_events', 'timestamp');
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_context_events_span ON context_events (span_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_context_events_agent ON context_events (agent_id, timestamp DESC);
