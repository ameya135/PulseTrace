from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db
from api.rbac import require_at_least

router = APIRouter(
    tags=["alerts"],
    dependencies=[Depends(require_at_least("viewer"))],
)


@router.get("/alerts")  # type: ignore[misc]
async def list_alerts(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """List rows from ``operational_alerts`` (analyzer, eval, circuit breaker)."""
    count_sql = "SELECT COUNT(*) FROM operational_alerts"
    select_sql = (
        "SELECT alert_id::text AS alert_id, session_id::text AS session_id,"
        " trace_id::text AS trace_id, alert_type, severity, message, source,"
        " llm_free, resolved, "
        ' "timestamp" AS timestamp '
        "FROM operational_alerts"
    )
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    filters: list[str] = []
    if session_id is not None:
        filters.append("session_id = :session_id")
        params["session_id"] = str(session_id)
    where = (" WHERE " + " AND ".join(filters)) if filters else ""
    count_r = await db.execute(text(count_sql + where), params)
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text(select_sql + where + ' ORDER BY "timestamp" DESC LIMIT :limit OFFSET :offset'),
        params,
    )
    items: list[dict[str, Any]] = []
    for row in rows_r.mappings():
        rmap = dict(row)
        if rmap.get("session_id") is None:
            rmap["session_id"] = ""
        else:
            rmap["session_id"] = str(rmap["session_id"])
        if rmap.get("trace_id") is not None:
            rmap["trace_id"] = str(rmap["trace_id"])
        ts = rmap.get("timestamp")
        if ts is not None and hasattr(ts, "isoformat"):
            rmap["timestamp"] = ts.isoformat()
        items.append(rmap)
    return {"items": items, "total": total, "limit": limit, "offset": offset}
