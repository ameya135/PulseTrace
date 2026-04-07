-- Circuit breaker schema: base tables are created in 001_initial.sql
-- (circuit_breaker_rules, circuit_breaker_events + hypertable + retention).
-- This migration exists for numbering parity with Docs/plans/2026-03-16-pulsetrace-full-implementation.md
-- and adds supplemental indexes for policy evaluation / dashboard queries.

CREATE INDEX IF NOT EXISTS idx_circuit_breaker_rules_enabled_trigger
    ON circuit_breaker_rules (enabled, trigger_type)
    WHERE enabled = TRUE;

CREATE INDEX IF NOT EXISTS idx_circuit_breaker_events_rule_triggered
    ON circuit_breaker_events (rule_id, triggered_at DESC);
