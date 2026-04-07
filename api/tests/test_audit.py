"""Audit log buffer."""

from __future__ import annotations

import pytest

from api.audit import AuditAction, log_event, query_events


@pytest.mark.asyncio
async def test_log_and_query_roundtrip() -> None:
    await log_event(
        actor_id="u1",
        actor_role="admin",
        action=AuditAction.create,
        resource_type="test",
        resource_id="r1",
    )
    evs = await query_events(resource_type="test", limit=5)
    assert len(evs) >= 1
    assert evs[0].actor_id == "u1"
    assert evs[0].action == AuditAction.create
