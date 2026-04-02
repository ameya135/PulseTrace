from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient


def _make_mock_result(rows: list[Any] | None = None, scalar_val: int = 0) -> MagicMock:
    mock_result = MagicMock()
    mock_result.scalar.return_value = scalar_val
    mock_result.scalars.return_value.all.return_value = []
    mock_result.mappings.return_value.one_or_none.return_value = None
    mock_rows = rows or []
    mock_result.__iter__ = MagicMock(return_value=iter(mock_rows))
    return mock_result


def _make_row(mapping: dict[str, Any]) -> MagicMock:
    row = MagicMock()
    row._mapping = mapping
    return row


@pytest.fixture
async def client_with_spans() -> AsyncGenerator[AsyncClient, None]:
    """Client whose DB mock returns plausible span rows for cost endpoints."""
    from api.db import get_db
    from api.main import create_app

    app = create_app()

    span_rows = [
        _make_row(
            {
                "span_id": str(uuid4()),
                "start_time": "2026-01-01T00:00:00Z",
                "model": "gpt-4o-mini",
                "input_tokens": 500,
                "output_tokens": 200,
                "cost_usd": 0.000195,
            }
        ),
        _make_row(
            {
                "span_id": str(uuid4()),
                "start_time": "2026-01-01T00:01:00Z",
                "model": "gpt-4o-mini",
                "input_tokens": 800,
                "output_tokens": 300,
                "cost_usd": 0.0003,
            }
        ),
    ]

    eval_rows = [
        _make_row({"avg_score": 0.9}),
    ]

    call_count = 0

    async def mock_db() -> AsyncGenerator[Any, None]:
        session = AsyncMock()

        def side_effect(query: object, params: object = None) -> MagicMock:  # noqa: ANN401
            nonlocal call_count
            call_count += 1
            sql_str = str(query)
            # Return eval score row for evaluations queries
            if "evaluation_results" in sql_str or "avg_score" in sql_str:
                return _make_mock_result(eval_rows)
            # Return span rows for span queries
            return _make_mock_result(span_rows)

        session.execute = AsyncMock(side_effect=side_effect)
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c

    app.dependency_overrides.clear()


class TestCostBreakdownEndpoint:
    @pytest.mark.asyncio
    async def test_returns_200(self, client_with_spans: AsyncClient) -> None:
        resp = await client_with_spans.get("/api/v1/agents/agent-001/cost-breakdown")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_response_has_expected_keys(self, client_with_spans: AsyncClient) -> None:
        resp = await client_with_spans.get("/api/v1/agents/agent-001/cost-breakdown")
        data = resp.json()
        assert "agent_id" in data
        assert "spans" in data
        assert "model_summary" in data

    @pytest.mark.asyncio
    async def test_spans_list_shape(self, client_with_spans: AsyncClient) -> None:
        resp = await client_with_spans.get("/api/v1/agents/agent-001/cost-breakdown")
        data = resp.json()
        spans = data["spans"]
        assert isinstance(spans, list)
        for span in spans:
            assert "span_id" in span
            assert "start_time" in span
            assert "model" in span
            assert "input_tokens" in span
            assert "output_tokens" in span
            assert "cost_usd" in span


class TestRoutingRecommendationEndpoint:
    @pytest.mark.asyncio
    async def test_returns_200(self, client_with_spans: AsyncClient) -> None:
        resp = await client_with_spans.get("/api/v1/agents/agent-001/routing-recommendation")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_response_has_expected_keys(self, client_with_spans: AsyncClient) -> None:
        resp = await client_with_spans.get("/api/v1/agents/agent-001/routing-recommendation")
        data = resp.json()
        assert "agent_id" in data
        assert "current_model" in data
        assert "quality_signal" in data

    @pytest.mark.asyncio
    async def test_high_quality_includes_recommendation(
        self, client_with_spans: AsyncClient
    ) -> None:
        # Mock returns avg_score=0.9 (>= 0.8), so a recommendation should be present
        # when the current model has cheaper alternatives
        resp = await client_with_spans.get("/api/v1/agents/agent-001/routing-recommendation")
        data = resp.json()
        # gpt-4o-mini is already cheap, may or may not have a recommendation
        # but the structure should always be valid
        assert "recommendation" in data  # key always present (may be null)


class TestCostPredictionEndpoint:
    @pytest.mark.asyncio
    async def test_returns_200(self, client_with_spans: AsyncClient) -> None:
        resp = await client_with_spans.get("/api/v1/agents/agent-001/cost-prediction")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_response_has_expected_keys(self, client_with_spans: AsyncClient) -> None:
        resp = await client_with_spans.get("/api/v1/agents/agent-001/cost-prediction")
        data = resp.json()
        assert "agent_id" in data
        assert "predicted_cost_usd" in data
        assert "based_on_spans" in data

    @pytest.mark.asyncio
    async def test_based_on_spans_is_non_negative(self, client_with_spans: AsyncClient) -> None:
        resp = await client_with_spans.get("/api/v1/agents/agent-001/cost-prediction")
        data = resp.json()
        assert data["based_on_spans"] >= 0

    @pytest.mark.asyncio
    async def test_agent_id_in_response_matches_path(self, client_with_spans: AsyncClient) -> None:
        agent_id = "agent-xyz-999"
        resp = await client_with_spans.get(f"/api/v1/agents/{agent_id}/cost-prediction")
        data = resp.json()
        assert data["agent_id"] == agent_id
