from __future__ import annotations

import pytest


@pytest.mark.integration
@pytest.mark.asyncio
async def test_timescaledb_reachable() -> None:
    from sqlalchemy import text

    from api.db import engine

    async with engine.begin() as conn:
        result = await conn.execute(text("SELECT 1"))
        assert result.scalar() == 1


@pytest.mark.integration
@pytest.mark.asyncio
async def test_spans_table_exists() -> None:
    from sqlalchemy import text

    from api.db import engine

    async with engine.begin() as conn:
        result = await conn.execute(
            text("SELECT table_name FROM information_schema.tables " "WHERE table_name='spans'")
        )
        assert result.scalar() == "spans"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_required_release_schema_tables_exist() -> None:
    from sqlalchemy import text

    from api.db import engine

    required_tables = {
        "workflow_traces",
        "spans",
        "evaluation_results",
        "users",
        "workspaces",
        "workspace_members",
        "subscriptions",
        "usage_events",
        "jwt_token_blacklist",
        "rate_limit_events",
        "tier4_cost_events",
    }

    async with engine.begin() as conn:
        result = await conn.execute(
            text("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_name = ANY(:table_names)
            """),
            {"table_names": list(required_tables)},
        )
        found = {str(row.table_name) for row in result}

    assert required_tables <= found


@pytest.mark.integration
@pytest.mark.asyncio
async def test_required_release_schema_columns_exist() -> None:
    from sqlalchemy import text

    from api.db import engine

    required_columns = {
        ("usage_events", "workspace_id"),
        ("usage_events", "event_type"),
        ("usage_events", "count"),
        ("usage_events", "recorded_at"),
        ("subscriptions", "workspace_id"),
        ("subscriptions", "stripe_subscription_id"),
        ("subscriptions", "stripe_price_id"),
        ("subscriptions", "plan"),
        ("subscriptions", "status"),
        ("tier4_cost_events", "provider"),
        ("tier4_cost_events", "model"),
        ("tier4_cost_events", "input_tokens"),
        ("tier4_cost_events", "output_tokens"),
        ("tier4_cost_events", "cost_usd"),
        ("tier4_cost_events", "occurred_at"),
    }

    async with engine.begin() as conn:
        result = await conn.execute(
            text("""
                SELECT table_name, column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = ANY(:table_names)
            """),
            {"table_names": sorted({table for table, _ in required_columns})},
        )
        found = {(str(row.table_name), str(row.column_name)) for row in result}

    assert required_columns <= found
