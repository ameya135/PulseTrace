"""Aggregations for dashboard analytics (latency percentiles, etc.)."""

from __future__ import annotations

from datetime import datetime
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


def _float(value: Any) -> float:
    return float(value or 0)


def _int(value: Any) -> int:
    return int(value or 0)


def _bucket(value: Any) -> str:
    return str(value.isoformat()) if hasattr(value, "isoformat") else str(value)


@router.get("/analytics/workflow-performance")  # type: ignore[misc]
async def workflow_performance(
    session_id: Annotated[UUID | None, Query()] = None,
    workflow_name: Annotated[str | None, Query()] = None,
    agent_id: Annotated[str | None, Query()] = None,
    model: Annotated[str | None, Query()] = None,
    interval: Annotated[Literal["hour", "day"], Query()] = "day",
    limit: Annotated[int, Query(ge=1, le=500)] = 90,
    start_after: Annotated[
        datetime | None,
        Query(description="UTC inclusive lower bound on workflow start_time"),
    ] = None,
    end_before: Annotated[
        datetime | None,
        Query(description="UTC exclusive upper bound on workflow start_time"),
    ] = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Workflow-level performance rollup for the dashboard overview."""
    unit = "day" if interval == "day" else "hour"
    bucket_expr = (
        "date_trunc('day', start_time)" if unit == "day" else "date_trunc('hour', start_time)"
    )

    trace_filters: list[str] = []
    span_filters: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    if session_id is not None:
        trace_filters.append("wt.session_id = CAST(:session_id AS uuid)")
        span_filters.append("s.session_id = CAST(:session_id AS uuid)")
        params["session_id"] = str(session_id)
    if workflow_name:
        trace_filters.append("wt.workflow_name = :workflow_name")
        params["workflow_name"] = workflow_name
    if start_after is not None:
        trace_filters.append("wt.start_time >= CAST(:start_after AS timestamptz)")
        span_filters.append("s.start_time >= CAST(:start_after AS timestamptz)")
        params["start_after"] = start_after
    if end_before is not None:
        trace_filters.append("wt.start_time < CAST(:end_before AS timestamptz)")
        span_filters.append("s.start_time < CAST(:end_before AS timestamptz)")
        params["end_before"] = end_before
    if agent_id:
        trace_filters.append(
            "EXISTS ("
            "SELECT 1 FROM spans sx "
            "WHERE sx.trace_id = wt.trace_id AND sx.agent_id = :agent_id"
            ")"
        )
        span_filters.append("s.agent_id = :agent_id")
        params["agent_id"] = agent_id
    if model:
        trace_filters.append(
            "EXISTS ("
            "SELECT 1 FROM spans sx "
            "WHERE sx.trace_id = wt.trace_id AND sx.model = :model"
            ")"
        )
        span_filters.append("s.model = :model")
        params["model"] = model

    trace_where = ("WHERE " + " AND ".join(trace_filters)) if trace_filters else ""
    summary_r = await db.execute(
        text(
            """
            WITH trace_scope AS (
                SELECT wt.*
                FROM workflow_traces wt
                """
            + trace_where
            + """
            ),
            span_scope AS (
                SELECT s.*
                FROM spans s
                WHERE s.trace_id IN (SELECT trace_id FROM trace_scope)
                """
            + ((" AND " + " AND ".join(span_filters)) if span_filters else "")
            + """
            ),
            eval_scope AS (
                SELECT er.score
                FROM evaluation_results er
                JOIN span_scope s ON s.span_id = er.span_id
            )
            SELECT
                COUNT(*)::bigint AS trace_count,
                COUNT(*) FILTER (WHERE status = 'completed')::bigint AS successful_traces,
                COUNT(*) FILTER (WHERE status IN ('failed', 'timed_out'))::bigint AS error_traces,
                COALESCE(SUM(span_count), 0)::bigint AS total_spans,
                COALESCE(SUM(total_cost_usd), 0)::double precision AS total_cost_usd,
                COALESCE(AVG(total_cost_usd), 0)::double precision AS avg_cost_per_run,
                percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms)
                    FILTER (WHERE duration_ms IS NOT NULL) AS p50_latency_ms,
                percentile_cont(0.9) WITHIN GROUP (ORDER BY duration_ms)
                    FILTER (WHERE duration_ms IS NOT NULL) AS p90_latency_ms,
                percentile_cont(0.99) WITHIN GROUP (ORDER BY duration_ms)
                    FILTER (WHERE duration_ms IS NOT NULL) AS p99_latency_ms,
                (SELECT AVG(score) FROM eval_scope)::double precision AS avg_eval_score
            FROM trace_scope
            """
        ),
        params,
    )
    summary_row = dict(summary_r.mappings().one())
    trace_count = _int(summary_row.get("trace_count"))
    error_traces = _int(summary_row.get("error_traces"))
    successful_traces = _int(summary_row.get("successful_traces"))

    series_r = await db.execute(
        text(
            """
            WITH trace_scope AS (
                SELECT wt.*
                FROM workflow_traces wt
                """
            + trace_where
            + """
            ),
            trace_series AS (
                SELECT """
            + bucket_expr
            + """ AS bucket,
                    COUNT(*)::bigint AS trace_count,
                    COUNT(*) FILTER (WHERE status = 'completed')::bigint AS success_count,
                    COUNT(*) FILTER (
                        WHERE status IN ('failed', 'timed_out')
                    )::bigint AS error_count,
                    COALESCE(SUM(total_cost_usd), 0)::double precision AS total_cost_usd,
                    percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms)
                        FILTER (WHERE duration_ms IS NOT NULL) AS p50_latency_ms,
                    percentile_cont(0.9) WITHIN GROUP (ORDER BY duration_ms)
                        FILTER (WHERE duration_ms IS NOT NULL) AS p90_latency_ms,
                    percentile_cont(0.99) WITHIN GROUP (ORDER BY duration_ms)
                        FILTER (WHERE duration_ms IS NOT NULL) AS p99_latency_ms
                FROM trace_scope
                GROUP BY 1
            ),
            eval_series AS (
                SELECT date_trunc('"""
            + unit
            + """', er.timestamp) AS bucket,
                    AVG(er.score)::double precision AS avg_eval_score
                FROM evaluation_results er
                JOIN spans s ON s.span_id = er.span_id
                WHERE s.trace_id IN (SELECT trace_id FROM trace_scope)
                GROUP BY 1
            )
            SELECT ts.*, es.avg_eval_score
            FROM trace_series ts
            LEFT JOIN eval_series es ON es.bucket = ts.bucket
            ORDER BY ts.bucket ASC
            LIMIT :limit
            """
        ),
        params,
    )

    failure_r = await db.execute(
        text(
            """
            SELECT COALESCE(failure_mode, status) AS failure_mode,
                   COUNT(*)::bigint AS trace_count
            FROM workflow_traces wt
            """
            + trace_where
            + """
            AND (failure_mode IS NOT NULL OR status IN ('failed', 'timed_out'))
            GROUP BY 1
            ORDER BY trace_count DESC
            LIMIT 10
            """
            if trace_where
            else """
            SELECT COALESCE(failure_mode, status) AS failure_mode,
                   COUNT(*)::bigint AS trace_count
            FROM workflow_traces wt
            WHERE failure_mode IS NOT NULL OR status IN ('failed', 'timed_out')
            GROUP BY 1
            ORDER BY trace_count DESC
            LIMIT 10
            """
        ),
        params,
    )

    model_r = await db.execute(
        text(
            """
            WITH trace_scope AS (
                SELECT wt.trace_id
                FROM workflow_traces wt
                """
            + trace_where
            + """
            )
            SELECT COALESCE(s.model, 'unknown') AS model,
                   COUNT(*)::bigint AS span_count,
                   COALESCE(SUM(s.cost_usd), 0)::double precision AS total_cost_usd
            FROM spans s
            WHERE s.trace_id IN (SELECT trace_id FROM trace_scope)
            """
            + ((" AND " + " AND ".join(span_filters)) if span_filters else "")
            + """
            GROUP BY 1
            ORDER BY total_cost_usd DESC, span_count DESC
            LIMIT 10
            """
        ),
        params,
    )

    bottleneck_r = await db.execute(
        text(
            """
            WITH trace_scope AS (
                SELECT wt.trace_id
                FROM workflow_traces wt
                """
            + trace_where
            + """
            )
            SELECT s.agent_id,
                   MAX(s.agent_name) AS agent_name,
                   MAX(s.framework) AS framework,
                   COUNT(*)::bigint AS span_count,
                   COALESCE(AVG(s.duration_ms), 0)::double precision AS avg_latency_ms,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY s.duration_ms)
                       FILTER (WHERE s.duration_ms IS NOT NULL) AS p95_latency_ms,
                   COALESCE(SUM(s.cost_usd), 0)::double precision AS total_cost_usd,
                   COUNT(*) FILTER (WHERE s.status != 'ok')::bigint AS error_count,
                   AVG(er.score)::double precision AS avg_eval_score
            FROM spans s
            LEFT JOIN evaluation_results er ON er.span_id = s.span_id
            WHERE s.trace_id IN (SELECT trace_id FROM trace_scope)
            """
            + ((" AND " + " AND ".join(span_filters)) if span_filters else "")
            + """
            GROUP BY s.agent_id
            ORDER BY error_count DESC, p95_latency_ms DESC NULLS LAST, total_cost_usd DESC
            LIMIT 20
            """
        ),
        params,
    )

    series: list[dict[str, Any]] = []
    for row in series_r.mappings():
        trace_total = _int(row.get("trace_count"))
        errors = _int(row.get("error_count"))
        successes = _int(row.get("success_count"))
        series.append(
            {
                "bucket": _bucket(row.get("bucket")),
                "trace_count": trace_total,
                "throughput": trace_total,
                "success_rate": successes / trace_total if trace_total else 0.0,
                "error_rate": errors / trace_total if trace_total else 0.0,
                "total_cost_usd": _float(row.get("total_cost_usd")),
                "p50_latency_ms": _float(row.get("p50_latency_ms")),
                "p90_latency_ms": _float(row.get("p90_latency_ms")),
                "p99_latency_ms": _float(row.get("p99_latency_ms")),
                "avg_eval_score": _float(row.get("avg_eval_score")),
            }
        )

    return {
        "interval": interval,
        "filters": {
            "session_id": str(session_id) if session_id else None,
            "workflow_name": workflow_name,
            "agent_id": agent_id,
            "model": model,
            "start_after": start_after.isoformat() if start_after else None,
            "end_before": end_before.isoformat() if end_before else None,
        },
        "summary": {
            "trace_count": trace_count,
            "success_rate": successful_traces / trace_count if trace_count else 0.0,
            "error_rate": error_traces / trace_count if trace_count else 0.0,
            "total_spans": _int(summary_row.get("total_spans")),
            "total_cost_usd": _float(summary_row.get("total_cost_usd")),
            "avg_cost_per_run": _float(summary_row.get("avg_cost_per_run")),
            "p50_latency_ms": _float(summary_row.get("p50_latency_ms")),
            "p90_latency_ms": _float(summary_row.get("p90_latency_ms")),
            "p99_latency_ms": _float(summary_row.get("p99_latency_ms")),
            "avg_eval_score": _float(summary_row.get("avg_eval_score")),
        },
        "series": series,
        "failure_modes": [
            {"failure_mode": str(r["failure_mode"]), "trace_count": _int(r["trace_count"])}
            for r in failure_r.mappings()
        ],
        "models": [
            {
                "model": str(r["model"]),
                "span_count": _int(r["span_count"]),
                "total_cost_usd": _float(r["total_cost_usd"]),
            }
            for r in model_r.mappings()
        ],
        "bottlenecks": [
            {
                "agent_id": str(r["agent_id"]),
                "agent_name": str(r["agent_name"]),
                "framework": str(r["framework"]),
                "span_count": _int(r["span_count"]),
                "avg_latency_ms": _float(r["avg_latency_ms"]),
                "p95_latency_ms": _float(r["p95_latency_ms"]),
                "total_cost_usd": _float(r["total_cost_usd"]),
                "error_count": _int(r["error_count"]),
                "avg_eval_score": _float(r["avg_eval_score"]),
            }
            for r in bottleneck_r.mappings()
        ],
    }
