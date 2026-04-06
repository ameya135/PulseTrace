from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import get_db
from api.models.circuit_breakers import (
    CircuitBreakerRuleCreate,
    CircuitBreakerRuleResponse,
    CircuitBreakerRuleUpdate,
)
from api.utils.database import SAFE_COLUMN_WHITELIST, validate_column_names, with_transaction
from api.utils.observability import StructuredLogger
from api.utils.validation import validate_alert_channel

logger = StructuredLogger(__name__)
router = APIRouter(tags=["circuit-breakers"])


@router.get("/circuit-breakers")
async def list_rules(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    count_r = await db.execute(text("SELECT COUNT(*) FROM circuit_breaker_rules"))
    total = count_r.scalar() or 0

    # Validate offset doesn't exceed total
    if offset > total:
        offset = max(0, total - 1)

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


@router.post("/circuit-breakers", status_code=201)
async def create_rule(
    body: CircuitBreakerRuleCreate,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rule_id = uuid4()
    now = datetime.now(tz=UTC)

    async with with_transaction(db):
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
                "rule_name": body.rule_name,
                "description": body.description,
                "trigger_type": body.trigger_type,
                "condition": json.dumps(body.condition.model_dump() if body.condition else {}),
                "action": body.action,
                "reroute_graph_id": str(body.reroute_graph_id)
                if body.reroute_graph_id
                else None,
                "alert_channels": json.dumps(body.alert_channels),
                "enabled": body.enabled,
                "created_at": now,
                "updated_at": now,
            },
        )

    # Audit log
    logger.info(
        f"Circuit breaker rule created",
        rule_id=str(rule_id),
        rule_name=body.rule_name,
        trigger_type=body.trigger_type,
        action=body.action,
        workspace_id=str(body.reroute_graph_id) if body.reroute_graph_id else None,
    )

    return {
        "rule_id": str(rule_id),
        "rule_name": body.rule_name,
        "trigger_type": body.trigger_type,
        "action": body.action,
        "enabled": body.enabled,
        "created_at": now.isoformat(),
    }


@router.get("/circuit-breakers/events")
async def list_circuit_breaker_events(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    rule_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    count_sql = "SELECT COUNT(*) FROM circuit_breaker_events"
    select_sql = "SELECT * FROM circuit_breaker_events"
    params: dict[str, Any] = {"limit": limit, "offset": offset}

    filters: list[str] = []
    if rule_id is not None:
        filters.append("rule_id = :rule_id")
        params["rule_id"] = str(rule_id)

    base_where = (" WHERE " + " AND ".join(filters)) if filters else "")

    count_r = await db.execute(text(count_sql + base_where), params)
    total = count_r.scalar() or 0

    # Validate offset doesn't exceed total
    if offset > total:
        offset = max(0, total - 1)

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


@router.get("/circuit-breakers/{rule_id}")
async def get_rule(
    rule_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    r = await db.execute(
        text("SELECT * FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    row = r.mappings().one_or_none()
    if row is None:
        logger.warning(f"Circuit breaker rule not found", rule_id=str(rule_id))
        raise HTTPException(status_code=404, detail="Circuit breaker rule not found")
    return dict(row)


@router.put("/circuit-breakers/{rule_id}")
async def update_rule(
    rule_id: UUID,
    body: CircuitBreakerRuleUpdate,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    existing = await db.execute(
        text("SELECT * FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    if existing.mappings().one_or_none() is None:
        logger.warning(f"Circuit breaker rule not found for update", rule_id=str(rule_id))
        raise HTTPException(status_code=404, detail="Circuit breaker rule not found")

    updates: list[str] = []
    params: dict[str, Any] = {"rule_id": str(rule_id)}

    # Map Pydantic model fields to database columns with validation
    field_mapping = [
        ("rule_name", "rule_name"),
        ("description", "description"),
        ("trigger_type", "trigger_type"),
        ("condition", "condition"),
        ("action", "action"),
        ("enabled", "enabled"),
        ("alert_channels", "alert_channels"),
    ]

    for field, column in field_mapping:
        val = getattr(body, field, None)
        if val is not None:
            continue

        # Validate column name is safe
        validate_column_names([column])

        if field in ("condition", "alert_channels"):
            # Serialize complex fields
            if field == "condition" and body.condition:
                val = json.dumps(body.condition.model_dump())
            else:
                val = json.dumps(val)

        updates.append(f"{column} = :{field}")
        params[field] = val

    if not updates:
        raise HTTPException(status_code=422, detail="No fields to update")

    updates.append("updated_at = :updated_at")
    params["updated_at"] = datetime.now(tz=UTC)

    set_clause = ", ".join(updates)

    async with with_transaction(db):
        await db.execute(
            text(f"UPDATE circuit_breaker_rules SET {set_clause} WHERE rule_id = :rule_id"),
            params,
        )

    # Audit log
    logger.info(
        f"Circuit breaker rule updated",
        rule_id=str(rule_id),
        updated_fields=list(params.keys()),
    )

    r = await db.execute(
        text("SELECT * FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    return dict(r.mappings().one())


@router.delete("/circuit-breakers/{rule_id}", status_code=204)
async def delete_rule(
    rule_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    # Check if rule exists
    existing = await db.execute(
        text("SELECT rule_name FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    if existing.mappings().one_or_none() is None:
        logger.warning(f"Circuit breaker rule not found for deletion", rule_id=str(rule_id))
        raise HTTPException(status_code=404, detail="Circuit breaker rule not found")

    async with with_transaction(db):
        r = await db.execute(
            text("DELETE FROM circuit_breaker_rules WHERE rule_id = :rid"),
            {"rid": str(rule_id)},
        )

    # Audit log
    logger.info(
        f"Circuit breaker rule deleted",
        rule_id=str(rule_id),
        row_count=r.rowcount,
    )
