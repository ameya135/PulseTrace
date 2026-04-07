"""Context events API."""

from __future__ import annotations

from uuid import uuid4

import pytest


class TestContextEventsAPI:
    @pytest.mark.asyncio
    async def test_list_context_events_by_span(self, client) -> None:
        resp = await client.get(f"/api/v1/context-events?span_id={uuid4()}")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "total" in data

    @pytest.mark.asyncio
    async def test_memory_map_for_session(self, client) -> None:
        resp = await client.get(f"/api/v1/context-events/memory-map/{uuid4()}")
        assert resp.status_code == 200
        data = resp.json()
        assert "agents" in data
        assert "keys" in data
        assert "matrix" in data
        assert "timeline" in data
