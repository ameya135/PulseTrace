from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

API_TEST_HEADERS = {"X-API-Key": "pytest-api-key"}


def _row(mapping: dict[str, Any]) -> MagicMock:
    row = MagicMock()
    row._mapping = mapping
    return row


def _result(
    rows: list[dict[str, Any]] | None = None,
    one: dict[str, Any] | None = None,
) -> MagicMock:
    mock = MagicMock()
    row_objs = [_row(r) for r in (rows or [])]
    mock.__iter__ = MagicMock(return_value=iter(row_objs))
    mappings = MagicMock()
    mappings.one.return_value = one or {}
    mappings.__iter__ = MagicMock(return_value=iter(rows or []))
    mock.mappings.return_value = mappings
    return mock


@pytest.mark.asyncio
async def test_workflow_performance_returns_summary_series_and_breakdowns() -> None:
    from api.db import get_db
    from api.main import create_app

    app = create_app()
    bucket = datetime(2026, 5, 29, tzinfo=UTC)

    responses = [
        _result(
            one={
                "trace_count": 3,
                "successful_traces": 2,
                "error_traces": 1,
                "total_spans": 9,
                "total_cost_usd": 1.5,
                "avg_cost_per_run": 0.5,
                "p50_latency_ms": 100.0,
                "p90_latency_ms": 200.0,
                "p99_latency_ms": 300.0,
                "avg_eval_score": 0.82,
            }
        ),
        _result(
            rows=[
                {
                    "bucket": bucket,
                    "trace_count": 3,
                    "success_count": 2,
                    "error_count": 1,
                    "total_cost_usd": 1.5,
                    "p50_latency_ms": 100.0,
                    "p90_latency_ms": 200.0,
                    "p99_latency_ms": 300.0,
                    "avg_eval_score": 0.82,
                }
            ]
        ),
        _result(rows=[{"failure_mode": "timeout", "trace_count": 1}]),
        _result(rows=[{"model": "gpt-4o-mini", "span_count": 5, "total_cost_usd": 0.75}]),
        _result(
            rows=[
                {
                    "agent_id": "planner",
                    "agent_name": "Planner",
                    "framework": "langgraph",
                    "span_count": 4,
                    "avg_latency_ms": 120.0,
                    "p95_latency_ms": 240.0,
                    "total_cost_usd": 0.9,
                    "error_count": 1,
                    "avg_eval_score": 0.7,
                }
            ]
        ),
    ]

    async def mock_db() -> AsyncGenerator[Any, None]:
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=responses)
        yield session

    app.dependency_overrides[get_db] = mock_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers=API_TEST_HEADERS,
    ) as client:
        resp = await client.get("/api/v1/analytics/workflow-performance")

    app.dependency_overrides.clear()

    assert resp.status_code == 200
    data = resp.json()
    assert data["summary"]["trace_count"] == 3
    assert data["summary"]["success_rate"] == pytest.approx(2 / 3)
    assert data["summary"]["error_rate"] == pytest.approx(1 / 3)
    assert data["series"][0]["bucket"] == bucket.isoformat()
    assert data["series"][0]["throughput"] == 3
    assert data["failure_modes"] == [{"failure_mode": "timeout", "trace_count": 1}]
    assert data["models"][0]["model"] == "gpt-4o-mini"
    assert data["bottlenecks"][0]["agent_id"] == "planner"


@pytest.mark.asyncio
async def test_workflow_performance_empty_db_returns_zeroed_shape() -> None:
    from api.db import get_db
    from api.main import create_app

    app = create_app()
    responses = [
        _result(one={}),
        _result(rows=[]),
        _result(rows=[]),
        _result(rows=[]),
        _result(rows=[]),
    ]

    async def mock_db() -> AsyncGenerator[Any, None]:
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=responses)
        yield session

    app.dependency_overrides[get_db] = mock_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers=API_TEST_HEADERS,
    ) as client:
        resp = await client.get("/api/v1/analytics/workflow-performance")

    app.dependency_overrides.clear()

    assert resp.status_code == 200
    data = resp.json()
    assert data["summary"]["trace_count"] == 0
    assert data["summary"]["success_rate"] == 0.0
    assert data["summary"]["p99_latency_ms"] == 0.0
    assert data["series"] == []
    assert data["bottlenecks"] == []
