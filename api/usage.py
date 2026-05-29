from __future__ import annotations

import time
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.pricing_tiers import get_tier_limits
from api.utils.database import with_transaction

_PLAN_CACHE_TTL_SECONDS = 300
_plan_cache: dict[str, tuple[float, str]] = {}


def _quota_limit_for_event(plan: str, event_type: str) -> int | None:
    limits = get_tier_limits(plan)
    quota_map: dict[str, int | None] = {
        "span_ingested": limits.get("spans_per_month"),
        "eval_run": limits.get("evals_per_month"),
        "tier4_call": None if limits.get("tier4_enabled") else 0,
    }
    return quota_map.get(event_type)


async def _get_workspace_plan(
    db: AsyncSession,
    workspace_id: str,
    *,
    for_update: bool = False,
) -> str | None:
    now = time.monotonic()
    if not for_update:
        cached = _plan_cache.get(workspace_id)
        if cached and now - cached[0] < _PLAN_CACHE_TTL_SECONDS:
            return cached[1]

    sql = "SELECT plan FROM workspaces WHERE workspace_id = :workspace_id"
    if for_update:
        sql += " FOR UPDATE"

    r = await db.execute(text(sql), {"workspace_id": workspace_id})
    row = r.mappings().one_or_none()
    if row is None:
        return None

    plan = str(row.plan)
    _plan_cache[workspace_id] = (now, plan)
    return plan


async def record_usage(
    db: AsyncSession,
    workspace_id: str,
    event_type: str,
    count: int = 1,
) -> None:
    await enforce_quota(db, workspace_id, event_type, count)


async def enforce_quota(
    db: AsyncSession,
    workspace_id: str,
    event_type: str,
    count: int = 1,
) -> None:
    """Atomically enforce quota and record usage.

    The workspace row is locked before the monthly usage sum is checked, so
    concurrent writers for the same workspace cannot both pass the same quota
    boundary.
    """
    if count < 1:
        raise ValueError("count must be positive")

    async with with_transaction(db):
        plan = await _get_workspace_plan(db, workspace_id, for_update=True)
        if plan is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")

        limit_val = _quota_limit_for_event(plan, event_type)
        if limit_val is not None:
            usage_r = await db.execute(
                text("""
                    SELECT COALESCE(SUM(count), 0) AS total
                    FROM usage_events
                    WHERE workspace_id = :workspace_id
                      AND event_type = :event_type
                      AND recorded_at >= date_trunc('month', NOW() AT TIME ZONE 'UTC')
                """),
                {"workspace_id": workspace_id, "event_type": event_type},
            )
            usage_row = usage_r.mappings().one_or_none()
            current = int(usage_row.total if usage_row else 0)
            if current + count > int(limit_val):
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Quota exceeded for {event_type}",
                )

        await db.execute(
            text("""
                INSERT INTO usage_events (workspace_id, event_type, count)
                VALUES (:workspace_id, :event_type, :count)
            """),
            {"workspace_id": workspace_id, "event_type": event_type, "count": count},
        )


async def record_usage_without_quota(
    db: AsyncSession,
    workspace_id: str,
    event_type: str,
    count: int = 1,
) -> None:
    """Record usage without quota checks for backfills/admin repair jobs."""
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
              AND recorded_at >= NOW() - (:period_days * INTERVAL '1 day')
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
                DATE(recorded_at AT TIME ZONE 'UTC') AS date,
                COALESCE(SUM(count) FILTER (WHERE event_type = 'span_ingested'), 0)
                    AS span_ingested,
                COALESCE(SUM(count) FILTER (WHERE event_type = 'eval_run'), 0)
                    AS eval_run,
                COALESCE(SUM(count) FILTER (WHERE event_type = 'tier4_call'), 0)
                    AS tier4_call
            FROM usage_events
            WHERE workspace_id = :workspace_id
              AND recorded_at >= NOW() - (:period_days * INTERVAL '1 day')
            GROUP BY DATE(recorded_at AT TIME ZONE 'UTC')
            ORDER BY DATE(recorded_at AT TIME ZONE 'UTC') DESC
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
    plan = await _get_workspace_plan(db, workspace_id)
    if plan is None:
        return False

    limit_val = _quota_limit_for_event(plan, event_type)
    if limit_val is None:
        return True

    usage_r = await db.execute(
        text("""
            SELECT COALESCE(SUM(count), 0) AS total
            FROM usage_events
            WHERE workspace_id = :workspace_id
              AND event_type = :event_type
              AND recorded_at >= date_trunc('month', NOW() AT TIME ZONE 'UTC')
        """),
        {"workspace_id": workspace_id, "event_type": event_type},
    )
    usage_row = usage_r.mappings().one_or_none()
    current = usage_row.total if usage_row else 0

    return bool(int(current) < int(limit_val))
