CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ─────────────────────────────────────────────────────────────────────────────
-- WORKSPACES — team isolation
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS workspaces (
    workspace_id      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name              TEXT        NOT NULL,
    slug              TEXT        NOT NULL UNIQUE,
    plan              TEXT        NOT NULL DEFAULT 'free' CHECK (plan IN ('free', 'pro_starter', 'pro_team', 'pro_enterprise')),
    stripe_customer_id TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- USERS
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    user_id        UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    email          TEXT        NOT NULL UNIQUE,
    password_hash  TEXT        NOT NULL,
    display_name   TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- WORKSPACE_MEMBERS — workspace membership
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS workspace_members (
    workspace_id UUID REFERENCES workspaces(workspace_id),
    user_id      UUID REFERENCES users(user_id),
    role         TEXT        NOT NULL DEFAULT 'member' CHECK (role IN ('owner', 'admin', 'member', 'viewer')),
    joined_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (workspace_id, user_id)
);

-- ─────────────────────────────────────────────────────────────────────────────
-- USAGE_EVENTS hypertable — usage metering
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS usage_events (
    event_id      UUID        NOT NULL DEFAULT gen_random_uuid(),
    workspace_id  UUID        NOT NULL REFERENCES workspaces(workspace_id),
    event_type    TEXT        NOT NULL CHECK (event_type IN ('span_ingested', 'eval_run', 'tier4_call')),
    count         INTEGER     NOT NULL DEFAULT 1,
    recorded_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (event_id, recorded_at)
);
SELECT create_hypertable('usage_events', 'recorded_at', if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS idx_usage_events_workspace_type_recorded_at
    ON usage_events (workspace_id, event_type, recorded_at DESC);

-- ─────────────────────────────────────────────────────────────────────────────
-- SUBSCRIPTIONS — Stripe subscriptions
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS subscriptions (
    subscription_id      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id         UUID        NOT NULL REFERENCES workspaces(workspace_id),
    stripe_subscription_id TEXT      NOT NULL UNIQUE,
    stripe_price_id      TEXT        NOT NULL,
    plan                 TEXT        NOT NULL,
    status               TEXT        NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'past_due', 'canceled', 'trialing')),
    current_period_start TIMESTAMPTZ NOT NULL,
    current_period_end   TIMESTAMPTZ NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─────────────────────────────────────────────────────────────────────────────
-- WAITLIST — Pro Cloud waitlist
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS waitlist (
    entry_id     UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    email        TEXT        NOT NULL UNIQUE,
    company      TEXT,
    use_case     TEXT,
    plan_interest TEXT       CHECK (plan_interest IN ('pro_starter', 'pro_team', 'pro_enterprise')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    contacted_at TIMESTAMPTZ
);
