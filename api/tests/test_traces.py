from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient


class TestHealthEndpoints:
    @pytest.mark.asyncio
    async def test_health_returns_200(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/health")
        assert resp.status_code == 200
        assert "status" in resp.json()

    @pytest.mark.asyncio
    async def test_status_returns_eval_info(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/status")
        assert resp.status_code == 200
        assert "eval_tier_max" in resp.json()


class TestTraceEndpoints:
    @pytest.mark.asyncio
    async def test_list_traces_returns_paginated(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/traces?limit=10&offset=0")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "total" in data

    @pytest.mark.asyncio
    async def test_get_trace_not_found(self, client: AsyncClient) -> None:
        resp = await client.get(f"/api/v1/traces/{uuid4()}")
        assert resp.status_code == 404


class TestIngest:
    @pytest.mark.asyncio
    async def test_bulk_span_ingest(self, client: AsyncClient) -> None:
        spans = [
            {
                "span_id": str(uuid4()),
                "trace_id": str(uuid4()),
                "session_id": str(uuid4()),
                "agent_id": "test-agent",
                "agent_name": "TestAgent",
                "framework": "custom",
                "operation_type": "llm_call",
                "start_time": "2026-01-01T00:00:00Z",
            }
        ]
        resp = await client.post("/api/v1/ingest/spans", json={"spans": spans})
        assert resp.status_code == 202
