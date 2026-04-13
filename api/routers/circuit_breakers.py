from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.audit import AuditAction, log_event
from api.auth import get_actor
from api.db import get_db
from api.models.circuit_breakers import (
    CircuitBreakerRuleCreate,
    CircuitBreakerRuleUpdate,
)
from api.rbac import require_at_least
from api.utils.database import validate_column_names, with_transaction
from api.utils.observability import StructuredLogger

logger = StructuredLogger(__name__)
router = APIRouter(
    tags=["circuit-breakers"],
    dependencies=[Depends(require_at_least("member"))],
)


@router.get("/circuit-breakers")  # type: ignore[misc]
async def list_rules(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: AsyncSession = Depends(get_db),  # noqa: B008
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


@router.post(  # type: ignore[misc]
    "/circuit-breakers",
    status_code=201,
    dependencies=[Depends(require_at_least("admin"))],
)
async def create_rule(
    body: CircuitBreakerRuleCreate,
    actor: Annotated[dict[str, Any], Depends(get_actor)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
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
                     :action, :reroute_graph_id, :alert_channels,
                     :enabled, :created_at, :updated_at)
            """),
            {
                "rule_id": str(rule_id),
                "rule_name": body.rule_name,
                "description": body.description,
                "trigger_type": body.trigger_type,
                "condition": json.dumps(body.condition.model_dump() if body.condition else {}),
                "action": body.action,
                "reroute_graph_id": str(body.reroute_graph_id) if body.reroute_graph_id else None,
                "alert_channels": json.dumps(body.alert_channels),
                "enabled": body.enabled,
                "created_at": now,
                "updated_at": now,
            },
        )

    await log_event(
        actor_id=str(actor.get("user_id", "unknown")),
        actor_role=str(actor.get("role", "unknown")),
        action=AuditAction.create,
        resource_type="circuit_breaker_rule",
        resource_id=str(rule_id),
        details={
            "rule_name": body.rule_name,
            "trigger_type": body.trigger_type,
            "action": body.action,
        },
    )

    return {
        "rule_id": str(rule_id),
        "rule_name": body.rule_name,
        "trigger_type": body.trigger_type,
        "action": body.action,
        "enabled": body.enabled,
        "created_at": now.isoformat(),
    }


@router.get("/circuit-breakers/events")  # type: ignore[misc]
async def list_circuit_breaker_events(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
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
        logger.warning("Circuit breaker rule not found", rule_id=str(rule_id))
        raise HTTPException(status_code=404, detail="Circuit breaker rule not found")
    return dict(row)


@router.put(  # type: ignore[misc]
    "/circuit-breakers/{rule_id}",
    dependencies=[Depends(require_at_least("admin"))],
)
async def update_rule(
    rule_id: UUID,
    body: CircuitBreakerRuleUpdate,
    actor: Annotated[dict[str, Any], Depends(get_actor)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    existing = await db.execute(
        text("SELECT * FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    if existing.mappings().one_or_none() is None:
        logger.warning("Circuit breaker rule not found for update", rule_id=str(rule_id))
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
        if val is None:
            continue

        validate_column_names([column])

        if field == "condition":
            val = json.dumps(body.condition.model_dump()) if body.condition else "{}"
        elif field == "alert_channels":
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

    await log_event(
        actor_id=str(actor.get("user_id", "unknown")),
        actor_role=str(actor.get("role", "unknown")),
        action=AuditAction.update,
        resource_type="circuit_breaker_rule",
        resource_id=str(rule_id),
        details={"updated_fields": list(params.keys())},
    )

    r = await db.execute(
        text("SELECT * FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    return dict(r.mappings().one())


@router.delete(  # type: ignore[misc]
    "/circuit-breakers/{rule_id}",
    status_code=204,
    dependencies=[Depends(require_at_least("admin"))],
)
async def delete_rule(
    rule_id: UUID,
    actor: Annotated[dict[str, Any], Depends(get_actor)],
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> None:
    # Check if rule exists
    existing = await db.execute(
        text("SELECT rule_name FROM circuit_breaker_rules WHERE rule_id = :rid"),
        {"rid": str(rule_id)},
    )
    if existing.mappings().one_or_none() is None:
        logger.warning("Circuit breaker rule not found for deletion", rule_id=str(rule_id))
        raise HTTPException(status_code=404, detail="Circuit breaker rule not found")

    async with with_transaction(db):
        r = await db.execute(
            text("DELETE FROM circuit_breaker_rules WHERE rule_id = :rid"),
            {"rid": str(rule_id)},
        )

    await log_event(
        actor_id=str(actor.get("user_id", "unknown")),
        actor_role=str(actor.get("role", "unknown")),
        action=AuditAction.delete,
        resource_type="circuit_breaker_rule",
        resource_id=str(rule_id),
        details={"row_count": r.rowcount},
    )
