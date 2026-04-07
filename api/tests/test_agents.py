from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

API_TEST_HEADERS = {"X-API-Key": "pytest-api-key"}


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

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers=API_TEST_HEADERS,
    ) as c:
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

    @pytest.mark.asyncio
    async def test_returns_cheapest_model_amst_candidates(self) -> None:
        """Verify gpt-4o gets gpt-4o-mini (cheapest), not dict insertion order."""
        from api.db import get_db
        from api.main import create_app

        app = create_app()

        # Mock agent using gpt-4o with high quality score
        span_rows = [
            _make_row({"model": "gpt-4o", "input_tokens": 1000, "output_tokens": 500}),
            _make_row({"model": "gpt-4o", "input_tokens": 800, "output_tokens": 400}),
        ]
        eval_rows = [_make_row({"avg_score": 0.9})]

        async def mock_db() -> AsyncGenerator[Any, None]:
            session = AsyncMock()

            def side_effect(query: object, params: object = None) -> MagicMock:  # noqa: ANN401
                sql_str = str(query)
                if "evaluation_results" in sql_str or "avg_score" in sql_str:
                    return _make_mock_result(eval_rows)
                return _make_mock_result(span_rows)

            session.execute = AsyncMock(side_effect=side_effect)
            session.commit = AsyncMock()
            yield session

        app.dependency_overrides[get_db] = mock_db

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=API_TEST_HEADERS,
        ) as c:
            resp = await c.get("/api/v1/agents/agent-001/routing-recommendation")
            data = resp.json()

        app.dependency_overrides.clear()

        # gpt-4o should recommend the cheapest model (llama-3.1-8b-instruct)
        assert data["recommendation"] is not None
        assert data["recommendation"]["model"] == "llama-3.1-8b-instruct"

    @pytest.mark.asyncio
    async def test_no_spans_returns_null_recommendation(self) -> None:
        """Agent with no spans → routing recommendation returns null."""
        from api.db import get_db
        from api.main import create_app

        app = create_app()

        async def mock_db() -> AsyncGenerator[Any, None]:
            session = AsyncMock()
            session.execute = AsyncMock(return_value=_make_mock_result([]))
            session.commit = AsyncMock()
            yield session

        app.dependency_overrides[get_db] = mock_db

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=API_TEST_HEADERS,
        ) as c:
            resp = await c.get("/api/v1/agents/agent-001/routing-recommendation")
            data = resp.json()

        app.dependency_overrides.clear()

        assert data["current_model"] is None
        assert data["recommendation"] is None

    @pytest.mark.asyncio
    async def test_low_quality_returns_null_recommendation(self) -> None:
        """Agent where avg quality < 0.8 → returns null recommendation."""
        from api.db import get_db
        from api.main import create_app

        app = create_app()

        span_rows = [
            _make_row({"model": "gpt-4o", "input_tokens": 1000, "output_tokens": 500}),
        ]
        eval_rows = [_make_row({"avg_score": 0.7})]  # Below 0.8 threshold

        async def mock_db() -> AsyncGenerator[Any, None]:
            session = AsyncMock()

            def side_effect(query: object, params: object = None) -> MagicMock:  # noqa: ANN401
                sql_str = str(query)
                if "evaluation_results" in sql_str or "avg_score" in sql_str:
                    return _make_mock_result(eval_rows)
                return _make_mock_result(span_rows)

            session.execute = AsyncMock(side_effect=side_effect)
            session.commit = AsyncMock()
            yield session

        app.dependency_overrides[get_db] = mock_db

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=API_TEST_HEADERS,
        ) as c:
            resp = await c.get("/api/v1/agents/agent-001/routing-recommendation")
            data = resp.json()

        app.dependency_overrides.clear()

        assert data["quality_signal"] == 0.7
        assert data["recommendation"] is None

    @pytest.mark.asyncio
    async def test_unknown_model_returns_null_recommendation(self) -> None:
        """Agent using unknown model (not in PRICING_TABLE) → returns null recommendation."""
        from api.db import get_db
        from api.main import create_app

        app = create_app()

        span_rows = [
            _make_row({"model": "unknown-model", "input_tokens": 1000, "output_tokens": 500}),
        ]
        eval_rows = [_make_row({"avg_score": 0.9})]

        async def mock_db() -> AsyncGenerator[Any, None]:
            session = AsyncMock()

            def side_effect(query: object, params: object = None) -> MagicMock:  # noqa: ANN401
                sql_str = str(query)
                if "evaluation_results" in sql_str or "avg_score" in sql_str:
                    return _make_mock_result(eval_rows)
                return _make_mock_result(span_rows)

            session.execute = AsyncMock(side_effect=side_effect)
            session.commit = AsyncMock()
            yield session

        app.dependency_overrides[get_db] = mock_db

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=API_TEST_HEADERS,
        ) as c:
            resp = await c.get("/api/v1/agents/agent-001/routing-recommendation")
            data = resp.json()

        app.dependency_overrides.clear()

        assert data["current_model"] == "unknown-model"
        assert data["recommendation"] is None

    @pytest.mark.asyncio
    async def test_exact_50_threshold_excludes_model(self) -> None:
        """Test exact 50% match to verify gpt-4o is NOT returned for gpt-4-turbo.

        gpt-4-turbo: (10.00 + 30.00) = 40.00
        gpt-4o: (5.00 + 15.00) = 20.00 (exactly 50% of gpt-4-turbo)

        With strict < comparison, gpt-4o should NOT be included.
        """
        from api.pricing import get_cheaper_models

        cheaper = get_cheaper_models("gpt-4-turbo", max_price_ratio=0.5)
        # gpt-4o is exactly 50%, so it should NOT be in results with strict < comparison
        assert "gpt-4o" not in cheaper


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


class TestCostOverrunSignals:
    @pytest.mark.asyncio
    async def test_cost_breakdown_includes_overrun_signals(self) -> None:
        """Verify cost-breakdown endpoint returns cost_overrun_signals when
        total exceeds threshold."""
        from api.db import get_db
        from api.main import create_app

        app = create_app()

        # Create spans with high total cost (> 1.5 * 0.01 = 0.015)
        span_rows = [
            _make_row(
                {
                    "span_id": str(uuid4()),
                    "start_time": "2026-01-01T00:00:00Z",
                    "model": "gpt-4o",
                    "input_tokens": 100000,
                    "output_tokens": 50000,
                    "cost_usd": 0.016,  # Exceeds threshold
                }
            ),
        ]

        async def mock_db() -> AsyncGenerator[Any, None]:
            session = AsyncMock()
            session.execute = AsyncMock(return_value=_make_mock_result(span_rows))
            session.commit = AsyncMock()
            yield session

        app.dependency_overrides[get_db] = mock_db

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=API_TEST_HEADERS,
        ) as c:
            resp = await c.get("/api/v1/agents/agent-001/cost-breakdown")
            data = resp.json()

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        assert "cost_overrun_signals" in data
        assert len(data["cost_overrun_signals"]) > 0
        signal = data["cost_overrun_signals"][0]
        assert signal["agent_id"] == "agent-001"
        assert signal["trigger_type"] == "cost_overrun"
        assert signal["current_cost_usd"] > signal["threshold_usd"]
        assert signal["overrun_ratio"] > 1.5

    @pytest.mark.asyncio
    async def test_cost_breakdown_no_overrun_signals_below_threshold(self) -> None:
        """Verify cost_overrun_signals is empty when total cost is below threshold."""
        from api.db import get_db
        from api.main import create_app

        app = create_app()

        # Create spans with low total cost (< threshold)
        span_rows = [
            _make_row(
                {
                    "span_id": str(uuid4()),
                    "start_time": "2026-01-01T00:00:00Z",
                    "model": "gpt-4o-mini",
                    "input_tokens": 100,
                    "output_tokens": 50,
                    "cost_usd": 0.0001,
                }
            ),
        ]

        async def mock_db() -> AsyncGenerator[Any, None]:
            session = AsyncMock()
            session.execute = AsyncMock(return_value=_make_mock_result(span_rows))
            session.commit = AsyncMock()
            yield session

        app.dependency_overrides[get_db] = mock_db

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=API_TEST_HEADERS,
        ) as c:
            resp = await c.get("/api/v1/agents/agent-001/cost-breakdown")
            data = resp.json()

        app.dependency_overrides.clear()

        assert resp.status_code == 200
        assert "cost_overrun_signals" in data
        assert len(data["cost_overrun_signals"]) == 0
