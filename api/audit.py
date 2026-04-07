"""Structured audit log — in-memory ring buffer plus optional append-only file."""

from __future__ import annotations

import asyncio
import os
from collections import deque
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AuditAction(str, Enum):
    read = "read"
    create = "create"
    update = "update"
    delete = "delete"
    access = "access"


class AuditEvent(BaseModel):
    timestamp: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
    actor_id: str
    actor_role: str
    action: AuditAction
    resource_type: str
    resource_id: str | None = None
    details: dict[str, Any] | None = None
    ip_address: str | None = None
    path: str | None = None
    method: str | None = None
    status_code: int | None = None


_max_events = int(os.getenv("PULSETRACE_AUDIT_MAX_EVENTS", "100000"))
_buffer: deque[AuditEvent] = deque(maxlen=_max_events)
_lock = asyncio.Lock()
_audit_file = os.getenv("PULSETRACE_AUDIT_LOG_FILE", "").strip() or None


async def log_event(
    *,
    actor_id: str,
    actor_role: str,
    action: AuditAction,
    resource_type: str,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    path: str | None = None,
    method: str | None = None,
    status_code: int | None = None,
) -> None:
    ev = AuditEvent(
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details,
        ip_address=ip_address,
        path=path,
        method=method,
        status_code=status_code,
    )
    async with _lock:
        _buffer.append(ev)
        if _audit_file:
            line = ev.model_dump_json()
            await asyncio.to_thread(_append_file, _audit_file, line)


def _append_file(path: str, line: str) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(line + "\n")


async def query_events(
    *,
    actor_id: str | None = None,
    action: AuditAction | None = None,
    resource_type: str | None = None,
    limit: int = 100,
) -> list[AuditEvent]:
    async with _lock:
        items = list(_buffer)
    out: list[AuditEvent] = []
    for ev in reversed(items):
        if actor_id and ev.actor_id != actor_id:
            continue
        if action and ev.action != action:
            continue
        if resource_type and ev.resource_type != resource_type:
            continue
        out.append(ev)
        if len(out) >= limit:
            break
    return out
