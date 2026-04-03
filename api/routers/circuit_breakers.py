from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db

router = APIRouter(tags=["circuit-breakers"])


@router.get("/circuit-breakers")  # type: ignore[misc]
async def list_rules(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    count_r = await db.execute(text("SELECT COUNT(*) FROM circuit_breaker_rules"))
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text(
            "SELECT * FROM circuit_breaker_rules"
            " ORDER BY created_at DESC LIMIT :limit OFFSET :offset"
        ),
        {"limit": limit, "offset": offset},
    )
    return {
        "items": [dict(r._mapping) for r in rows_r],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/circuit-breakers", status_code=201)  # type: ignore[misc]
async def create_rule(
    body: dict[str, Any],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    rule_name = body.get("rule_name")
    trigger_type = body.get("trigger_type")
    action = body.get("action")
    condition = body.get("condition", {})

    if not rule_name:
        raise HTTPException(status_code=422, detail="rule_name is required")
    if trigger_type not in ("loop", "cost_overrun", "stall", "error_rate", "quality_threshold"):
        raise HTTPException(status_code=422, detail="invalid trigger_type")
    if action not in ("halt", "pause_and_alert", "reroute"):
        raise HTTPException(status_code=422, detail="invalid action")

    rule_id = uuid4()
    now = datetime.now(tz=UTC)
    await db.execute(
        text("""
            INSERT INTO circuit_breaker_rules
                (rule_id, rule_name, description, trigger_type, condition,
                 action, reroute_graph_id, alert_channels, enabled, created_at, updated_at)
            VALUES
                (:rule_id, :rule_name, :description, :trigger_type, :condition,
                 :action, :reroute_graph_id, :alert_channels, :enabled, :created_at, :updated_at)
        """),
        {
            "rule_id": str(rule_id),
            "rule_name": rule_name,
            "description": body.get("description"),
            "trigger_type": trigger_type,
            "condition": json.dumps(condition),
            "action": action,
            "reroute_graph_id": str(body["reroute_graph_id"])
            if body.get("reroute_graph_id")
            else None,
            "alert_channels": json.dumps(body.get("alert_channels", [])),
            "enabled": body.get("enabled", True),
            "created_at": now,
            "updated_at": now,
        },
    )
    await db.commit()
    return {
        "rule_id": str(rule_id),
        "rule_name": rule_name,
        "trigger_type": trigger_type,
        "action": action,
        "enabled": body.get("enabled", True),
        "created_at": now.isoformat(),
    }


@router.get("/circuit-breakers/events")  # type: ignore[misc]
async def list_circuit_breaker_events(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    rule_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    count_sql = "SELECT COUNT(*) FROM circuit_breaker_events"
    select_sql = "SELECT * FROM circuit_breaker_events"
    params: dict[str, Any] = {"limit": limit, "offset": offset}

    filters: list[str] = []
    if rule_id is not None:
        filters.append("rule_id = :rule_id")
        params["rule_id"] = str(rule_id)

    base_where = (" WHERE " + " AND ".join(filters)) if filters else ""

    count_r = await db.execute(text(count_sql + base_where), params)
    total = count_r.scalar() or 0
    rows_r = await db.execute(
        text(select_sql + base_where + " ORDER BY triggered_at DESC LIMIT :limit OFFSET :offset"),
        params,
    )
    return {
        "items": [dict(r._mapping) for r in rows_r],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/circuit-breakers/{rule_id}")  # type: ignore[misc]
async def get_rule(
    rule_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    r = await db.execute(
        text("SELECT * FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    row = r.mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    return dict(row)


@router.put("/circuit-breakers/{rule_id}")  # type: ignore[misc]
async def update_rule(
    rule_id: UUID,
    body: dict[str, Any],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    existing = await db.execute(
        text("SELECT * FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    if existing.mappings().one_or_none() is None:
        raise HTTPException(status_code=404, detail="Rule not found")

    updates: list[str] = []
    params: dict[str, Any] = {"rule_id": str(rule_id)}

    for field, column in [
        ("rule_name", "rule_name"),
        ("description", "description"),
        ("trigger_type", "trigger_type"),
        ("condition", "condition"),
        ("action", "action"),
        ("enabled", "enabled"),
        ("alert_channels", "alert_channels"),
    ]:
        if field in body:
            val = body[field]
            if field in ("condition", "alert_channels"):
                val = json.dumps(val)
            updates.append(f"{column} = :{field}")
            params[field] = val

    if not updates:
        raise HTTPException(status_code=422, detail="No fields to update")

    updates.append("updated_at = :updated_at")
    params["updated_at"] = datetime.now(tz=UTC)

    set_clause = ", ".join(updates)
    await db.execute(
        text(f"UPDATE circuit_breaker_rules SET {set_clause} WHERE rule_id = :rule_id"),  # noqa: S608
        params,
    )
    await db.commit()
    r = await db.execute(
        text("SELECT * FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    return dict(r.mappings().one())


@router.delete("/circuit-breakers/{rule_id}", status_code=204)  # type: ignore[misc]
async def delete_rule(
    rule_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    r = await db.execute(
        text("DELETE FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    if r.rowcount == 0:
        raise HTTPException(status_code=404, detail="Rule not found")
    await db.commit()
