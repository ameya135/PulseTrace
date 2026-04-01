from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db

router = APIRouter(tags=["evaluations"])


@router.get("/evaluations/summary")  # type: ignore[misc]
async def evaluations_summary(
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    r = await db.execute(
        text("""
            SELECT
                COUNT(*) AS total_evaluations,
                COUNT(*) FILTER (WHERE llm_call_made = FALSE) AS llm_free_count,
                COUNT(*) FILTER (WHERE verdict = 'pass') AS pass_count,
                COUNT(*) FILTER (WHERE verdict = 'warn') AS warn_count,
                COUNT(*) FILTER (WHERE verdict = 'fail') AS fail_count,
                ROUND(AVG(latency_ms)::numeric, 2) AS avg_latency_ms
            FROM evaluation_results
        """)
    )
    row = dict(r.mappings().one())
    total = row.get("total_evaluations") or 0
    llm_free = row.get("llm_free_count") or 0
    row["llm_free_savings_pct"] = round(llm_free / total * 100, 1) if total > 0 else 0.0
    return row


@router.get("/evaluations")  # type: ignore[misc]
async def list_evaluations(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    evaluation_type: Optional[str] = None,  # noqa: UP007
    verdict: Optional[str] = None,  # noqa: UP007
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    conditions = []
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if evaluation_type is not None:
        conditions.append("evaluation_type = :evaluation_type")
        params["evaluation_type"] = evaluation_type
    if verdict is not None:
        conditions.append("verdict = :verdict")
        params["verdict"] = verdict
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    count_r = await db.execute(
        text(f"SELECT COUNT(*) FROM evaluation_results {where}"),  # noqa: S608
        params,
    )
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text(
            f"SELECT * FROM evaluation_results {where}"  # noqa: S608
            " ORDER BY timestamp DESC LIMIT :limit OFFSET :offset"
        ),
        params,
    )
    return {
        "items": [dict(r._mapping) for r in rows_r],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
