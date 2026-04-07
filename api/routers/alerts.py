from __future__ import annotations

from typing import Any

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
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Exposes warn/fail evaluation results as alerts (Phase 1)."""
    count_r = await db.execute(
        text("SELECT COUNT(*) FROM evaluation_results WHERE verdict IN ('warn', 'fail')")
    )
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text("""
            SELECT * FROM evaluation_results
            WHERE verdict IN ('warn', 'fail')
            ORDER BY timestamp DESC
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
