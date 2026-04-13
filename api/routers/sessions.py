from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db
from api.rbac import require_at_least

router = APIRouter(
    tags=["sessions"],
    dependencies=[Depends(require_at_least("viewer"))],
)


@router.get("/sessions")  # type: ignore[misc]
async def list_sessions(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    count_r = await db.execute(text("SELECT COUNT(DISTINCT session_id) FROM workflow_traces"))
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text("""
            SELECT session_id,
                   MIN(start_time) AS first_seen,
                   MAX(start_time) AS last_seen,
                   MIN(start_time) AS start_time,
                   MAX(start_time) AS end_time,
                   COUNT(*) AS trace_count,
                   SUM(span_count)::bigint AS span_count,
                   SUM(total_cost_usd) AS total_cost_usd,
                   CASE
                       WHEN bool_or(status = 'running') THEN 'running'
                       WHEN bool_or(status IN ('failed', 'timed_out')) THEN 'failed'
                       ELSE 'completed'
                   END AS status
            FROM workflow_traces
            GROUP BY session_id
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


@router.get("/sessions/{session_id}")  # type: ignore[misc]
async def get_session(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    r = await db.execute(
        text("""
            SELECT session_id,
                   MIN(start_time) AS first_seen,
                   MAX(start_time) AS last_seen,
                   MIN(start_time) AS start_time,
                   MAX(start_time) AS end_time,
                   COUNT(*) AS trace_count,
                   SUM(span_count)::bigint AS span_count,
                   SUM(total_cost_usd) AS total_cost_usd,
                   SUM(total_input_tokens) AS total_input_tokens,
                   SUM(total_output_tokens) AS total_output_tokens,
                   CASE
                       WHEN bool_or(status = 'running') THEN 'running'
                       WHEN bool_or(status IN ('failed', 'timed_out')) THEN 'failed'
                       ELSE 'completed'
                   END AS status
            FROM workflow_traces
            WHERE session_id = :sid
            GROUP BY session_id
        """),
        {"sid": str(session_id)},
    )
    row = r.mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return dict(row)


@router.get("/sessions/{session_id}/traces")  # type: ignore[misc]
async def get_session_traces(
    session_id: UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    count_r = await db.execute(
        text("SELECT COUNT(*) FROM workflow_traces WHERE session_id = :sid"),
        {"sid": str(session_id)},
    )
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text(
            "SELECT * FROM workflow_traces WHERE session_id = :sid"
            " ORDER BY start_time DESC LIMIT :limit OFFSET :offset"
        ),
        {"sid": str(session_id), "limit": limit, "offset": offset},
    )
    return {
        "items": [dict(r._mapping) for r in rows_r],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
