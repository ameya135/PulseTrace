from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.ch_reads import (
    clickhouse_reader,
    normalize_eval_row,
    normalize_span_row,
    use_clickhouse_for_analytics_reads,
)
from api.db import get_db
from api.rbac import require_at_least

router = APIRouter(
    tags=["traces"],
    dependencies=[Depends(require_at_least("viewer"))],
)


@router.get("/traces")  # type: ignore[misc]
async def list_traces(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session_id: UUID | None = None,
    status: str | None = None,
    min_total_cost: Annotated[
        float | None,
        Query(description="Minimum workflow total_cost_usd"),
    ] = None,
    max_total_cost: Annotated[
        float | None,
        Query(description="Maximum workflow total_cost_usd"),
    ] = None,
    start_after: Annotated[
        datetime | None,
        Query(description="Include traces with start_time >= this (UTC)"),
    ] = None,
    end_before: Annotated[
        datetime | None,
        Query(description="Include traces with start_time <= this (UTC)"),
    ] = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """List workflow traces with optional filtering.

    SQL safety invariant: only hardcoded column names appear in SQL text;
    all user-supplied values are passed exclusively as bind parameters.
    """
    # Build parameterized SQL — only hardcoded column names, no user values in SQL text
    count_sql = "SELECT COUNT(*) FROM workflow_traces"
    select_sql = "SELECT * FROM workflow_traces"
    params: dict[str, Any] = {"limit": limit, "offset": offset}

    filters: list[str] = []
    if session_id is not None:
        filters.append("session_id = :session_id")
        params["session_id"] = str(session_id)
    if status is not None:
        filters.append("status = :status")
        params["status"] = status
    if min_total_cost is not None:
        filters.append("total_cost_usd >= :min_total_cost")
        params["min_total_cost"] = min_total_cost
    if max_total_cost is not None:
        filters.append("total_cost_usd <= :max_total_cost")
        params["max_total_cost"] = max_total_cost
    if start_after is not None:
        filters.append("start_time >= :start_after")
        params["start_after"] = start_after
    if end_before is not None:
        filters.append("start_time <= :end_before")
        params["end_before"] = end_before

    base_where = (" WHERE " + " AND ".join(filters)) if filters else ""

    count_r = await db.execute(text(count_sql + base_where), params)
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text(select_sql + base_where + " ORDER BY start_time DESC LIMIT :limit OFFSET :offset"),
        params,
    )
    items = [dict(r._mapping) for r in rows_r]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/traces/{trace_id}")  # type: ignore[misc]
async def get_trace(
    trace_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    r = await db.execute(
        text("SELECT * FROM workflow_traces WHERE trace_id = :tid"),
        {"tid": str(trace_id)},
    )
    row = r.mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return dict(row)


@router.get("/traces/{trace_id}/spans")  # type: ignore[misc]
async def get_trace_spans(
    trace_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[dict[str, Any]]:
    if use_clickhouse_for_analytics_reads():
        ch = clickhouse_reader()
        if ch is not None:
            rows = await asyncio.to_thread(ch.query_spans, str(trace_id))
            return [normalize_span_row(x) for x in rows]
    r = await db.execute(
        text("SELECT * FROM spans WHERE trace_id = :tid ORDER BY start_time"),
        {"tid": str(trace_id)},
    )
    return [dict(row._mapping) for row in r]


@router.get("/traces/{trace_id}/graph")  # type: ignore[misc]
async def get_trace_graph(
    trace_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    r = await db.execute(
        text("SELECT * FROM agent_graphs WHERE trace_id = :tid ORDER BY last_updated DESC LIMIT 1"),
        {"tid": str(trace_id)},
    )
    row = r.mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Graph not found for trace")
    return dict(row)


@router.get("/traces/{trace_id}/evaluations")  # type: ignore[misc]
async def get_trace_evaluations(
    trace_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[dict[str, Any]]:
    if use_clickhouse_for_analytics_reads():
        ch = clickhouse_reader()
        if ch is not None:
            rows = await asyncio.to_thread(ch.query_evaluations, str(trace_id))
            return [normalize_eval_row(x) for x in rows]
    r = await db.execute(
        text("SELECT * FROM evaluation_results WHERE trace_id = :tid ORDER BY timestamp DESC"),
        {"tid": str(trace_id)},
    )
    return [dict(row._mapping) for row in r]


@router.post(
    "/ingest/spans",
    status_code=202,
    dependencies=[Depends(require_at_least("member"))],
)  # type: ignore[misc]
async def ingest_spans(
    body: dict[str, Any],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    spans = body.get("spans", [])
    for span in spans:
        await db.execute(
            text("""
                INSERT INTO spans (
                    span_id, trace_id, session_id, agent_id, agent_name,
                    framework, operation_type, start_time, status, otel_attributes
                ) VALUES (
                    :span_id, :trace_id, :session_id, :agent_id, :agent_name,
                    :framework, :operation_type, :start_time, :status, :otel_attributes
                )
                ON CONFLICT (span_id, start_time) DO NOTHING
            """),
            {
                "span_id": span.get("span_id"),
                "trace_id": span.get("trace_id"),
                "session_id": span.get("session_id"),
                "agent_id": span.get("agent_id"),
                "agent_name": span.get("agent_name"),
                "framework": span.get("framework", "custom"),
                "operation_type": span.get("operation_type"),
                "start_time": span.get("start_time"),
                "status": span.get("status", "ok"),
                "otel_attributes": span.get("otel_attributes", "{}"),
            },
        )
    await db.commit()
    return {"accepted": len(spans)}
