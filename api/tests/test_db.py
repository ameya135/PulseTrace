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
