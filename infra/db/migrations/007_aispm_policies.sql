-- Durable AISPM policy definitions (replaces process-local dict on API restart)
CREATE TABLE IF NOT EXISTS aispm_policies (
    policy_id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                 TEXT        NOT NULL,
    max_risk_score       DOUBLE PRECISION NOT NULL CHECK (max_risk_score >= 0 AND max_risk_score <= 1000),
    action               TEXT        NOT NULL CHECK (action IN ('allow', 'warn', 'halt', 'reroute')),
    max_tool_permissions INTEGER CHECK (max_tool_permissions IS NULL OR (max_tool_permissions >= 0 AND max_tool_permissions <= 500)),
    allowed_scopes       JSONB,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_aispm_policies_name ON aispm_policies (name);
