from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db

router = APIRouter(tags=["agents"])


@router.get("/agents")  # type: ignore[misc]
async def list_agents(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    count_r = await db.execute(text("SELECT COUNT(DISTINCT agent_id) FROM spans"))
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text("""
            SELECT agent_id, agent_name, framework,
                   COUNT(*) AS span_count,
                   SUM(cost_usd) AS total_cost_usd,
                   MAX(start_time) AS last_seen
            FROM spans
            GROUP BY agent_id, agent_name, framework
            ORDER BY last_seen DESC
            LIMIT :limit OFFSET :offset
        """),
        {"limit": limit, "offset": offset},
    )
    return {
        "items": [dict(r._mapping) for r in rows_r],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/agents/{agent_id}/history")  # type: ignore[misc]
async def get_agent_history(
    agent_id: str,
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[dict[str, Any]]:
    r = await db.execute(
        text("""
            SELECT span_id, trace_id, session_id, start_time, end_time,
                   duration_ms, input_tokens, output_tokens, cost_usd, status
            FROM spans WHERE agent_id = :agent_id
            ORDER BY start_time DESC LIMIT :limit
        """),
        {"agent_id": agent_id, "limit": limit},
    )
    return [dict(row._mapping) for row in r]
