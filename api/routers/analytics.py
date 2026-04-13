"""Aggregations for dashboard analytics (latency percentiles, etc.)."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db
from api.rbac import require_at_least

router = APIRouter(
    tags=["analytics"],
    dependencies=[Depends(require_at_least("viewer"))],
)


@router.get("/analytics/latency-series")  # type: ignore[misc]
async def latency_series(
    session_id: Annotated[UUID | None, Query()] = None,
    model: Annotated[
        str | None,
        Query(description="Filter spans by gen_ai model"),
    ] = None,
    interval: Annotated[Literal["hour", "day"], Query()] = "day",
    limit: Annotated[int, Query(ge=1, le=500)] = 60,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """p50/p90/p99 of span duration per time bucket (UTC)."""
    unit = "day" if interval == "day" else "hour"
    filters: list[str] = ["duration_ms IS NOT NULL", "duration_ms > 0"]
    params: dict[str, Any] = {"limit": limit}
    if session_id is not None:
        filters.append("session_id = CAST(:sid AS uuid)")
        params["sid"] = str(session_id)
    if model:
        filters.append("model = :model")
        params["model"] = model
    where_sql = " AND ".join(filters)
    bucket_expr = (
        "date_trunc('day', start_time)" if unit == "day" else "date_trunc('hour', start_time)"
    )
    latency_sql = (
        "SELECT "
        + bucket_expr
        + """ AS bucket,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms) AS p50_ms,
                   percentile_cont(0.9) WITHIN GROUP (ORDER BY duration_ms) AS p90_ms,
                   percentile_cont(0.99) WITHIN GROUP (ORDER BY duration_ms) AS p99_ms,
                   COUNT(*)::bigint AS span_count
            FROM spans
            WHERE """
        + where_sql
        + """
            GROUP BY 1
            ORDER BY 1 ASC
            LIMIT :limit
            """
    )
    rows_r = await db.execute(
        text(latency_sql),
        params,
    )
    points: list[dict[str, Any]] = []
    for row in rows_r.mappings():
        b = row["bucket"]
        bucket_iso = b.isoformat() if hasattr(b, "isoformat") else str(b)
        points.append(
            {
                "bucket": bucket_iso,
                "p50_ms": float(row["p50_ms"] or 0),
                "p90_ms": float(row["p90_ms"] or 0),
                "p99_ms": float(row["p99_ms"] or 0),
                "span_count": int(row["span_count"] or 0),
            }
        )
    return {
        "interval": interval,
        "session_id": str(session_id) if session_id else None,
        "points": points,
    }
