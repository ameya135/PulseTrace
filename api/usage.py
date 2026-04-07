from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.pricing_tiers import get_tier_limits


async def record_usage(
    db: AsyncSession,
    workspace_id: str,
    event_type: str,
    count: int = 1,
) -> None:
    await db.execute(
        text("""
            INSERT INTO usage_events (workspace_id, event_type, count)
            VALUES (:workspace_id, :event_type, :count)
        """),
        {"workspace_id": workspace_id, "event_type": event_type, "count": count},
    )
    await db.commit()


async def get_usage_summary(
    db: AsyncSession,
    workspace_id: str,
    period_days: int = 30,
) -> dict[str, Any]:
    r = await db.execute(
        text("""
            SELECT
                COALESCE(SUM(count) FILTER (WHERE event_type = 'span_ingested'), 0)
                    AS span_ingested,
                COALESCE(SUM(count) FILTER (WHERE event_type = 'eval_run'), 0)
                    AS eval_run,
                COALESCE(SUM(count) FILTER (WHERE event_type = 'tier4_call'), 0)
                    AS tier4_call
            FROM usage_events
            WHERE workspace_id = :workspace_id
              AND recorded_at >= NOW() - INTERVAL '1 day' * :period_days
        """),
        {"workspace_id": workspace_id, "period_days": period_days},
    )
    row = r.mappings().one_or_none()
    if row is None:
        return {
            "workspace_id": workspace_id,
            "span_ingested": 0,
            "eval_run": 0,
            "tier4_call": 0,
            "period_days": period_days,
        }
    return {**dict(row), "workspace_id": workspace_id, "period_days": period_days}


async def get_daily_usage(
    db: AsyncSession,
    workspace_id: str,
    period_days: int = 30,
) -> list[dict[str, Any]]:
    r = await db.execute(
        text("""
            SELECT
                DATE(recorded_at) AS date,
                COALESCE(SUM(count) FILTER (WHERE event_type = 'span_ingested'), 0)
                    AS span_ingested,
                COALESCE(SUM(count) FILTER (WHERE event_type = 'eval_run'), 0)
                    AS eval_run,
                COALESCE(SUM(count) FILTER (WHERE event_type = 'tier4_call'), 0)
                    AS tier4_call
            FROM usage_events
            WHERE workspace_id = :workspace_id
              AND recorded_at >= NOW() - INTERVAL '1 day' * :period_days
            GROUP BY DATE(recorded_at)
            ORDER BY DATE(recorded_at) DESC
        """),
        {"workspace_id": workspace_id, "period_days": period_days},
    )
    return [
        {
            "date": str(row.date) if row.date else None,
            "span_ingested": row.span_ingested,
            "eval_run": row.eval_run,
            "tier4_call": row.tier4_call,
        }
        for row in r
    ]


async def check_quota(
    db: AsyncSession,
    workspace_id: str,
    event_type: str,
) -> bool:
    r = await db.execute(
        text("""
            SELECT plan FROM workspaces WHERE workspace_id = :workspace_id
        """),
        {"workspace_id": workspace_id},
    )
    row = r.mappings().one_or_none()
    if row is None:
        return False

    plan = row.plan
    limits = get_tier_limits(plan)

    quota_map: dict[str, str | None] = {
        "span_ingested": limits.get("spans_per_month"),
        "eval_run": limits.get("evals_per_month"),
        "tier4_call": None if limits.get("tier4_enabled") else "0",
    }

    limit_val = quota_map.get(event_type)
    if limit_val is None:
        return True

    usage_r = await db.execute(
        text("""
            SELECT COALESCE(SUM(count), 0) AS total
            FROM usage_events
            WHERE workspace_id = :workspace_id
              AND event_type = :event_type
              AND recorded_at >= DATE_TRUNC('month', NOW())
        """),
        {"workspace_id": workspace_id, "event_type": event_type},
    )
    usage_row = usage_r.mappings().one_or_none()
    current = usage_row.total if usage_row else 0

    return bool(current < int(limit_val))
