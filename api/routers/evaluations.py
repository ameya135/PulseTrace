from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db
from api.rbac import require_at_least
from eval.tier4.cost_tracker import Tier4CostTracker

router = APIRouter(
    tags=["evaluations"],
    dependencies=[Depends(require_at_least("viewer"))],
)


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
    """List evaluation results with optional filtering.

    SQL safety invariant: only hardcoded column names appear in SQL text;
    all user-supplied values are passed exclusively as bind parameters.
    """
    # Build parameterized SQL — only hardcoded column names, no user values in SQL text
    count_sql = "SELECT COUNT(*) FROM evaluation_results"
    select_sql = "SELECT * FROM evaluation_results"
    params: dict[str, Any] = {"limit": limit, "offset": offset}

    filters: list[str] = []
    if evaluation_type is not None:
        filters.append("evaluation_type = :evaluation_type")
        params["evaluation_type"] = evaluation_type
    if verdict is not None:
        filters.append("verdict = :verdict")
        params["verdict"] = verdict

    base_where = (" WHERE " + " AND ".join(filters)) if filters else ""

    count_r = await db.execute(text(count_sql + base_where), params)
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text(select_sql + base_where + " ORDER BY timestamp DESC LIMIT :limit OFFSET :offset"),
        params,
    )
    return {
        "items": [dict(r._mapping) for r in rows_r],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/evaluations/tier4/usage")  # type: ignore[misc]
async def tier4_usage() -> dict[str, Any]:
    tracker = Tier4CostTracker.get_instance()
    return {
        "summary": tracker.get_summary(),
        "daily": tracker.get_daily_usage(),
    }
