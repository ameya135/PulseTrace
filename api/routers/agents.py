from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db
from api.pricing import get_cheaper_models
from api.rbac import require_at_least

router = APIRouter(
    tags=["agents"],
    dependencies=[Depends(require_at_least("viewer"))],
)


@router.get("/agents")  # type: ignore[misc]
async def list_agents(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session_id: str | None = Query(
        None, description="Filter agents that have spans in this session"
    ),
    model: str | None = Query(None, description="Filter spans by model"),
    agent_id: str | None = Query(None, description="Filter to a single agent_id"),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    filters: list[str] = []
    count_params: dict[str, Any] = {}
    if session_id:
        filters.append("session_id = CAST(:sid AS uuid)")
        count_params["sid"] = session_id
    if model:
        filters.append("model = :model")
        count_params["model"] = model
    if agent_id:
        filters.append("agent_id = :agent_id")
        count_params["agent_id"] = agent_id
    session_filter = ("WHERE " + " AND ".join(filters)) if filters else ""
    count_sql = "SELECT COUNT(DISTINCT agent_id) FROM spans " + session_filter
    count_r = await db.execute(text(count_sql), count_params)
    total = count_r.scalar() or 0
    list_agents_sql = (
        """
            SELECT agent_id, agent_name, framework,
                   COUNT(*) AS span_count,
                   SUM(cost_usd) AS total_cost_usd,
                   MAX(start_time) AS last_seen
            FROM spans
            """
        + session_filter
        + """
            GROUP BY agent_id, agent_name, framework
            ORDER BY last_seen DESC
            LIMIT :limit OFFSET :offset
            """
    )
    rows_r = await db.execute(
        text(list_agents_sql),
        {**count_params, "limit": limit, "offset": offset},
    )
    return {
        "items": [dict(r._mapping) for r in rows_r],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/agents/cost-trend")  # type: ignore[misc]
async def agents_cost_trend(
    session_id: str | None = Query(None, description="Restrict to spans in this session"),
    interval: Literal["hour", "day"] = Query(
        "day",
        description="Time bucket for aggregation (UTC)",
    ),
    limit: int = Query(60, ge=1, le=500, description="Max number of buckets returned"),
    model: str | None = Query(None),
    agent_id: str | None = Query(None),
    min_cost_usd: float | None = Query(None, description="Per-span cost floor"),
    max_cost_usd: float | None = Query(None, description="Per-span cost ceiling"),
    start_after: Annotated[
        datetime | None,
        Query(description="UTC inclusive lower bound on start_time"),
    ] = None,
    end_before: Annotated[
        datetime | None,
        Query(description="UTC exclusive upper bound on start_time"),
    ] = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Time-series of total cost and span volume from ``spans`` (primary DB)."""
    unit = "day" if interval == "day" else "hour"
    filters: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    if session_id:
        filters.append("session_id = CAST(:sid AS uuid)")
        params["sid"] = session_id
    if model:
        filters.append("model = :model")
        params["model"] = model
    if agent_id:
        filters.append("agent_id = :agent_id")
        params["agent_id"] = agent_id
    if min_cost_usd is not None:
        filters.append("cost_usd >= :min_cost_usd")
        params["min_cost_usd"] = min_cost_usd
    if max_cost_usd is not None:
        filters.append("cost_usd <= :max_cost_usd")
        params["max_cost_usd"] = max_cost_usd
    if start_after is not None:
        filters.append("start_time >= CAST(:start_after AS timestamptz)")
        params["start_after"] = start_after
    if end_before is not None:
        filters.append("start_time < CAST(:end_before AS timestamptz)")
        params["end_before"] = end_before
    where_clause = ("WHERE " + " AND ".join(filters)) if filters else ""
    bucket_expr = (
        "date_trunc('day', start_time)" if unit == "day" else "date_trunc('hour', start_time)"
    )
    cost_trend_sql = (
        "SELECT "
        + bucket_expr
        + """ AS bucket,
                   COALESCE(SUM(cost_usd), 0)::double precision AS total_cost_usd,
                   COUNT(*)::bigint AS span_count
            FROM spans
            """
        + where_clause
        + """
            GROUP BY 1
            ORDER BY 1 ASC
            LIMIT :limit
            """
    )
    rows_r = await db.execute(
        text(cost_trend_sql),
        params,
    )
    series: list[dict[str, Any]] = []
    for row in rows_r.mappings():
        b = row["bucket"]
        bucket_iso = b.isoformat() if hasattr(b, "isoformat") else str(b)
        series.append(
            {
                "bucket": bucket_iso,
                "total_cost_usd": float(row["total_cost_usd"] or 0),
                "span_count": int(row["span_count"] or 0),
            }
        )
    return {
        "interval": interval,
        "session_id": session_id,
        "points": series,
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


@router.get("/agents/{agent_id}/cost-breakdown")  # type: ignore[misc]
async def get_agent_cost_breakdown(
    agent_id: str,
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Per-span cost breakdown for an agent, plus a model-level summary."""
    rows_r = await db.execute(
        text("""
            SELECT span_id, session_id, start_time, model,
                   input_tokens, output_tokens, cost_usd
            FROM spans
            WHERE agent_id = :agent_id
            ORDER BY start_time DESC
            LIMIT :limit
        """),
        {"agent_id": agent_id, "limit": limit},
    )
    spans = [dict(row._mapping) for row in rows_r]

    # Build per-model summary
    model_totals: dict[str, dict[str, Any]] = {}
    for span in spans:
        model = span.get("model") or "unknown"
        if model not in model_totals:
            model_totals[model] = {
                "model": model,
                "span_count": 0,
                "total_input_tokens": 0,
                "total_output_tokens": 0,
                "total_cost_usd": 0.0,
            }
        entry = model_totals[model]
        entry["span_count"] += 1
        entry["total_input_tokens"] += span.get("input_tokens") or 0
        entry["total_output_tokens"] += span.get("output_tokens") or 0
        entry["total_cost_usd"] += float(span.get("cost_usd") or 0.0)

    # Compute total cost
    total_cost_usd = sum(float(span.get("cost_usd") or 0.0) for span in spans)

    # Compute cost-overrun signals
    from api.pricing import CostOverrunSignal

    cost_overrun_signals: list[dict[str, Any]] = []
    overrun_threshold = 1.5  # hardcoded for now, will be configurable in Task 2.3

    if total_cost_usd > 0:
        threshold_usd = 0.01  # default threshold: 1 cent
        if total_cost_usd > threshold_usd * overrun_threshold:
            # Get session_id from first span if available
            session_id = str(spans[0].get("session_id") or "unknown") if spans else "unknown"
            overrun_ratio = total_cost_usd / threshold_usd
            signal = CostOverrunSignal(
                agent_id=agent_id,
                session_id=session_id,
                current_cost_usd=total_cost_usd,
                threshold_usd=threshold_usd,
                overrun_ratio=overrun_ratio,
            )
            cost_overrun_signals.append(signal.__dict__)

    return {
        "agent_id": agent_id,
        "spans": spans,
        "model_summary": list(model_totals.values()),
        "total_cost_usd": total_cost_usd,
        "cost_overrun_signals": cost_overrun_signals,
    }


@router.get("/agents/{agent_id}/routing-recommendation")  # type: ignore[misc]
async def get_agent_routing_recommendation(
    agent_id: str,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Suggest a lower-cost model when quality signal is acceptable (>= 0.8)."""
    # Get the most-used model in recent 100 spans
    spans_r = await db.execute(
        text("""
            SELECT model, input_tokens, output_tokens, cost_usd
            FROM spans
            WHERE agent_id = :agent_id AND model IS NOT NULL
            ORDER BY start_time DESC
            LIMIT 100
        """),
        {"agent_id": agent_id},
    )
    span_rows = [dict(row._mapping) for row in spans_r]

    # Determine dominant model (most frequent)
    model_counts: dict[str, int] = {}
    for row in span_rows:
        m = row.get("model") or "unknown"
        model_counts[m] = model_counts.get(m, 0) + 1
    current_model = max(model_counts, key=lambda m: model_counts[m]) if model_counts else None

    # Get average eval score for this agent
    eval_r = await db.execute(
        text("""
            SELECT AVG(er.score) AS avg_score
            FROM evaluation_results er
            JOIN spans s ON er.span_id = s.span_id
            WHERE s.agent_id = :agent_id
        """),
        {"agent_id": agent_id},
    )
    eval_rows = [dict(row._mapping) for row in eval_r]
    avg_score: float | None = None
    if eval_rows:
        raw = eval_rows[0].get("avg_score")
        if raw is not None:
            avg_score = float(raw)

    quality_signal = avg_score if avg_score is not None else 1.0

    recommendation: dict[str, Any] | None = None
    if current_model and quality_signal >= 0.8:
        cheaper = get_cheaper_models(current_model, max_price_ratio=0.5)
        if cheaper:
            # Pick the cheapest among the cheaper alternatives
            from api.pricing import _combined_price

            recommended_model = min(cheaper, key=_combined_price)
            # Estimate savings based on pricing table
            from api.pricing import PRICING_TABLE

            if current_model in PRICING_TABLE and recommended_model in PRICING_TABLE:
                cur_price = sum(PRICING_TABLE[current_model])
                rec_price = sum(PRICING_TABLE[recommended_model])
                estimated_savings_pct = round((1 - rec_price / cur_price) * 100, 1)
            else:
                estimated_savings_pct = None

            recommendation = {
                "model": recommended_model,
                "estimated_savings_pct": estimated_savings_pct,
                "quality_signal": quality_signal,
            }

    return {
        "agent_id": agent_id,
        "current_model": current_model,
        "quality_signal": quality_signal,
        "recommendation": recommendation,
    }


@router.get("/agents/{agent_id}/cost-prediction")  # type: ignore[misc]
async def get_agent_cost_prediction(
    agent_id: str,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Predict next-execution cost as the average of the last 30 spans' cost_usd values."""
    rows_r = await db.execute(
        text("""
            SELECT cost_usd
            FROM spans
            WHERE agent_id = :agent_id AND cost_usd IS NOT NULL
            ORDER BY start_time DESC
            LIMIT 30
        """),
        {"agent_id": agent_id},
    )
    costs = [
        float(row._mapping["cost_usd"])
        for row in rows_r
        if row._mapping.get("cost_usd") is not None
    ]
    based_on = len(costs)
    predicted = sum(costs) / based_on if based_on > 0 else None

    return {
        "agent_id": agent_id,
        "predicted_cost_usd": predicted,
        "based_on_spans": based_on,
    }
