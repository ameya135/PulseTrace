"""Shared context (Memory Map) REST endpoints."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db
from api.rbac import require_at_least

router = APIRouter(
    tags=["context-events"],
    dependencies=[Depends(require_at_least("viewer"))],
)


@router.get("/context-events")  # type: ignore[misc]
async def list_context_events(
    span_id: UUID | None = None,
    session_id: UUID | None = None,
    agent_id: str | None = None,
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """List context events, optionally filtered by span, session (via spans join), or agent."""
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    where: list[str] = []
    if span_id:
        where.append("ce.span_id = CAST(:span_id AS uuid)")
        params["span_id"] = str(span_id)
    if session_id:
        where.append(
            "ce.span_id IN (SELECT span_id FROM spans WHERE session_id = CAST(:session_id AS uuid))"
        )
        params["session_id"] = str(session_id)
    if agent_id:
        where.append("ce.agent_id = :agent_id")
        params["agent_id"] = agent_id
    wh = (" WHERE " + " AND ".join(where)) if where else ""
    count_r = await db.execute(
        text(f"SELECT COUNT(*) FROM context_events ce{wh}"),
        params,
    )
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text(
            f"""
            SELECT ce.event_id, ce.span_id, ce.event_type, ce.context_key, ce.agent_id,
                   ce.timestamp, ce.value_hash, ce.value_preview, ce.value_size_bytes, ce.found
            FROM context_events ce
            {wh}
            ORDER BY ce.timestamp DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    )
    items = [dict(r._mapping) for r in rows_r]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/context-events/memory-map/{session_id}")  # type: ignore[misc]
async def memory_map(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Aggregated agents × keys matrix and timeline for a session."""
    r = await db.execute(
        text(
            """
            SELECT ce.event_id, ce.span_id, ce.event_type, ce.context_key, ce.agent_id,
                   ce.timestamp, ce.value_hash, ce.value_preview, ce.value_size_bytes, ce.found
            FROM context_events ce
            INNER JOIN spans s ON s.span_id = ce.span_id
            WHERE s.session_id = CAST(:sid AS uuid)
            ORDER BY ce.timestamp ASC
            """
        ),
        {"sid": str(session_id)},
    )
    events = [dict(row._mapping) for row in r]
    agents = sorted({str(e["agent_id"]) for e in events})
    keys = sorted({str(e["context_key"]) for e in events})
    matrix: dict[str, dict[str, str]] = {}
    for e in events:
        aid = str(e["agent_id"])
        k = str(e["context_key"])
        et = str(e["event_type"])
        matrix.setdefault(aid, {})
        # last event wins for cell display
        matrix[aid][k] = et
    return {
        "session_id": str(session_id),
        "agents": agents,
        "keys": keys,
        "matrix": matrix,
        "timeline": events,
    }
