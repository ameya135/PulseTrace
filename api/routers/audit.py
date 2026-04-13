"""Audit log query API (admin-only)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from api.audit import AuditAction, query_events
from api.auth import get_actor
from api.rbac import require_at_least

router = APIRouter(tags=["audit"], dependencies=[Depends(require_at_least("admin"))])


@router.get("/audit/logs")  # type: ignore[misc]
async def list_audit_logs(
    _actor: Annotated[dict[str, Any], Depends(get_actor)],
    actor_id: str | None = None,
    action: AuditAction | None = None,
    resource_type: str | None = None,
    limit: int = Query(100, ge=1, le=1000),
) -> dict[str, Any]:
    events = await query_events(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        limit=limit,
    )
    return {
        "items": [e.model_dump(mode="json") for e in events],
        "total": len(events),
    }
