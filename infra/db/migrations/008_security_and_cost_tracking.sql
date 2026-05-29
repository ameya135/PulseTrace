-- Security and cost-tracking support tables for Phase 2 hardening.

CREATE TABLE IF NOT EXISTS jwt_token_blacklist (
    jti          TEXT        PRIMARY KEY,
    token_hash   TEXT        NOT NULL UNIQUE,
    expires_at   TIMESTAMPTZ NOT NULL,
    revoked_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reason       TEXT
);
CREATE INDEX IF NOT EXISTS idx_jwt_token_blacklist_expires_at
    ON jwt_token_blacklist (expires_at);

CREATE TABLE IF NOT EXISTS rate_limit_events (
    event_id      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    bucket_key    TEXT        NOT NULL,
    route         TEXT,
    allowed       BOOLEAN     NOT NULL,
    retry_after_s INTEGER,
    occurred_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_rate_limit_events_bucket_time
    ON rate_limit_events (bucket_key, occurred_at DESC);

CREATE TABLE IF NOT EXISTS tier4_cost_events (
    event_id      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    provider      TEXT        NOT NULL,
    model         TEXT        NOT NULL,
    task_type     TEXT,
    request_id    TEXT,
    input_tokens  INTEGER     NOT NULL CHECK (input_tokens >= 0),
    output_tokens INTEGER     NOT NULL CHECK (output_tokens >= 0),
    cost_usd      NUMERIC(18, 10) NOT NULL CHECK (cost_usd >= 0),
    occurred_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_tier4_cost_events_time
    ON tier4_cost_events (occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_tier4_cost_events_provider_model
    ON tier4_cost_events (provider, model, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_tier4_cost_events_task_type
    ON tier4_cost_events (task_type, occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_usage_events_workspace_month
    ON usage_events (workspace_id, event_type, recorded_at DESC);
