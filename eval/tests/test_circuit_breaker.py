from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pulsetrace_core.models import Span


def make_span(**kwargs: object) -> Span:
    defaults: dict[str, object] = {
        "span_id": uuid4(),
        "trace_id": uuid4(),
        "session_id": uuid4(),
        "agent_id": "agent-1",
        "agent_name": "Agent 1",
        "framework": "langgraph",
        "operation_type": "llm_call",
        "start_time": datetime.now(tz=UTC),
    }
    defaults.update(kwargs)
    return Span(**defaults)


def _make_mock_result(rows: list[Any] | None = None, scalar_val: int = 0) -> MagicMock:
    mock_result = MagicMock()
    mock_result.scalar.return_value = scalar_val
    mock_result.scalars.return_value.all.return_value = rows or []
    mock_result.mappings.return_value.one_or_none.return_value = None
    mock_result.mappings.return_value.all.return_value = rows or []
    mock_result.mappings.return_value.one.return_value = {}
    mock_result.rowcount = 0
    mock_rows = rows or []
    mock_result.__iter__ = MagicMock(return_value=iter(mock_rows))
    return mock_result


async def _mock_db() -> AsyncGenerator[Any, None]:
    session = AsyncMock()
    session.execute = AsyncMock(return_value=_make_mock_result())
    session.commit = AsyncMock()
    yield session


@pytest.fixture()
async def cb_client(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[AsyncClient, None]:
    from api.db import get_db
    from api.main import create_app

    monkeypatch.setenv("PULSETRACE_API_KEY", "pytest-api-key")
    app = create_app()
    app.dependency_overrides[get_db] = _mock_db
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": "pytest-api-key"},
    ) as c:
        yield c
    app.dependency_overrides.clear()


class TestCircuitBreakerRouter:
    @pytest.mark.asyncio
    async def test_create_rule(self, cb_client: AsyncClient) -> None:
        resp = await cb_client.post(
            "/api/v1/circuit-breakers",
            json={
                "rule_name": "loop-halt",
                "description": "Halt on loop detection",
                "trigger_type": "loop",
                "condition": {},
                "action": "halt",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["rule_name"] == "loop-halt"
        assert data["trigger_type"] == "loop"
        assert data["action"] == "halt"

    @pytest.mark.asyncio
    async def test_create_rule_invalid_trigger(self, cb_client: AsyncClient) -> None:
        resp = await cb_client.post(
            "/api/v1/circuit-breakers",
            json={
                "rule_name": "bad",
                "trigger_type": "invalid",
                "action": "halt",
            },
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_list_rules_empty(self, cb_client: AsyncClient) -> None:
        resp = await cb_client.get("/api/v1/circuit-breakers")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "total" in data

    @pytest.mark.asyncio
    async def test_get_rule_not_found(self, cb_client: AsyncClient) -> None:
        resp = await cb_client.get(f"/api/v1/circuit-breakers/{uuid4()}")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_update_rule_not_found(self, cb_client: AsyncClient) -> None:
        resp = await cb_client.put(
            f"/api/v1/circuit-breakers/{uuid4()}",
            json={"enabled": False},
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_delete_rule_not_found(self, cb_client: AsyncClient) -> None:
        resp = await cb_client.delete(f"/api/v1/circuit-breakers/{uuid4()}")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_list_events(self, cb_client: AsyncClient) -> None:
        resp = await cb_client.get("/api/v1/circuit-breakers/events")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data


class TestCircuitBreakerEngine:
    @pytest.mark.asyncio
    async def test_loop_alert_triggers_loop_rule(self) -> None:
        from eval.circuit_breaker_engine import CircuitBreakerEngine

        mock_redis = AsyncMock()
        engine = CircuitBreakerEngine(redis_client=mock_redis, db_session_factory=None)
        engine._rules_cache = [
            {
                "rule_id": "r1",
                "rule_name": "loop-halt",
                "trigger_type": "loop",
                "condition": {},
                "action": "halt",
                "alert_channels": [],
                "enabled": True,
            }
        ]
        engine._rules_cache_ts = 99999999.0

        alert = {
            "alert_type": "loop_detected",
            "severity": "critical",
            "trace_id": "t1",
            "session_id": "s1",
            "agent_id": "a1",
        }
        events = await engine.evaluate_alert(alert)
        assert len(events) == 1
        assert events[0]["action_taken"] == "halt"

    @pytest.mark.asyncio
    async def test_quality_threshold_triggers_on_consecutive_low_scores(self) -> None:
        from eval.circuit_breaker_engine import CircuitBreakerEngine

        mock_redis = AsyncMock()
        engine = CircuitBreakerEngine(redis_client=mock_redis, db_session_factory=None)
        engine._rules_cache = [
            {
                "rule_id": "r2",
                "rule_name": "quality-halt",
                "trigger_type": "quality_threshold",
                "condition": {"threshold": 0.6, "consecutive": 3, "metric": "score"},
                "action": "pause_and_alert",
                "alert_channels": [],
                "enabled": True,
            }
        ]
        engine._rules_cache_ts = 99999999.0

        for i in range(2):
            eval_result = {
                "span_id": f"span-{i}",
                "trace_id": "t1",
                "score": 0.3,
                "verdict": "warn",
                "evaluation_type": "faithfulness",
            }
            events = await engine.evaluate_eval_result(eval_result)
            assert len(events) == 0

        eval_result = {
            "span_id": "span-2",
            "trace_id": "t1",
            "score": 0.3,
            "verdict": "warn",
            "evaluation_type": "faithfulness",
        }
        events = await engine.evaluate_eval_result(eval_result)
        assert len(events) == 1
        assert events[0]["action_taken"] == "pause_and_alert"

    @pytest.mark.asyncio
    async def test_quality_threshold_does_not_trigger_on_mixed_scores(self) -> None:
        from eval.circuit_breaker_engine import CircuitBreakerEngine

        mock_redis = AsyncMock()
        engine = CircuitBreakerEngine(redis_client=mock_redis, db_session_factory=None)
        engine._rules_cache = [
            {
                "rule_id": "r3",
                "rule_name": "quality-halt",
                "trigger_type": "quality_threshold",
                "condition": {"threshold": 0.6, "consecutive": 3, "metric": "score"},
                "action": "halt",
                "alert_channels": [],
                "enabled": True,
            }
        ]
        engine._rules_cache_ts = 99999999.0

        scores = [0.3, 0.9, 0.3]
        for i, s in enumerate(scores):
            eval_result = {
                "span_id": f"span-{i}",
                "trace_id": "t1",
                "score": s,
                "verdict": "warn" if s < 0.5 else "pass",
                "evaluation_type": "faithfulness",
            }
            events = await engine.evaluate_eval_result(eval_result)
        assert len(events) == 0

    @pytest.mark.asyncio
    async def test_cost_overrun_rule_matches(self) -> None:
        from eval.circuit_breaker_engine import CircuitBreakerEngine

        engine = CircuitBreakerEngine(redis_client=AsyncMock(), db_session_factory=None)
        rule = {
            "trigger_type": "cost_overrun",
            "condition": {"threshold_usd": 5.0},
        }
        alert = {"details": {"current_cost_usd": 10.0}}
        assert engine._matches_condition(alert, "cost_overrun", rule["condition"]) is True
        assert engine._matches_condition(alert, "cost_overrun", {"threshold_usd": 20.0}) is False

    @pytest.mark.asyncio
    async def test_error_rate_rule_matches(self) -> None:
        from eval.circuit_breaker_engine import CircuitBreakerEngine

        engine = CircuitBreakerEngine(redis_client=AsyncMock(), db_session_factory=None)
        alert = {"details": {"error_count": 6, "total_count": 10}}
        assert engine._matches_condition(alert, "error_rate", {"threshold": 0.5}) is True
        assert engine._matches_condition(alert, "error_rate", {"threshold": 0.8}) is False

    @pytest.mark.asyncio
    async def test_reroute_action_includes_graph_id(self) -> None:
        from eval.circuit_breaker_engine import CircuitBreakerEngine

        mock_redis = AsyncMock()
        engine = CircuitBreakerEngine(redis_client=mock_redis, db_session_factory=None)
        engine._rules_cache = [
            {
                "rule_id": "r4",
                "rule_name": "loop-reroute",
                "trigger_type": "loop",
                "condition": {},
                "action": "reroute",
                "reroute_graph_id": "fallback-graph-1",
                "alert_channels": [],
                "enabled": True,
            }
        ]
        engine._rules_cache_ts = 99999999.0

        alert = {
            "alert_type": "loop_detected",
            "severity": "warn",
            "trace_id": "t1",
            "session_id": "s1",
        }
        events = await engine.evaluate_alert(alert)
        assert len(events) == 1
        assert events[0]["action_taken"] == "reroute"

        publish_call = mock_redis.xadd.call_args
        published_data = json.loads(publish_call[0][1]["data"])
        assert published_data["reroute_graph_id"] == "fallback-graph-1"

    @pytest.mark.asyncio
    async def test_alert_dispatched_to_slack(self) -> None:
        from eval.circuit_breaker_engine import CircuitBreakerEngine

        mock_redis = AsyncMock()
        engine = CircuitBreakerEngine(redis_client=mock_redis, db_session_factory=None)
        engine._rules_cache = [
            {
                "rule_id": "r5",
                "rule_name": "loop-slack",
                "trigger_type": "loop",
                "condition": {},
                "action": "halt",
                "alert_channels": ["slack"],
                "enabled": True,
            }
        ]
        engine._rules_cache_ts = 99999999.0

        with patch(
            "eval.circuit_breaker_engine.AlertDispatcher.dispatch", new_callable=AsyncMock
        ) as mock_dispatch:
            alert = {"alert_type": "loop_detected", "severity": "critical", "trace_id": "t1"}
            await engine.evaluate_alert(alert)
            mock_dispatch.assert_called_once()
            call_alert = mock_dispatch.call_args[0][0]
            assert call_alert["action_taken"] == "halt"

    @pytest.mark.asyncio
    async def test_risk_score_threshold_triggers(self) -> None:
        from eval.circuit_breaker_engine import CircuitBreakerEngine

        mock_redis = AsyncMock()
        engine = CircuitBreakerEngine(redis_client=mock_redis, db_session_factory=None)
        engine._rules_cache = [
            {
                "rule_id": "r-risk",
                "rule_name": "aispm-risk",
                "trigger_type": "risk_score_threshold",
                "condition": {"max_risk_score": 700.0},
                "action": "halt",
                "alert_channels": [],
                "enabled": True,
            }
        ]
        engine._rules_cache_ts = 99999999.0

        events = await engine.evaluate_risk_score(
            agent_id="admin", risk_score=750.0, trace_id="t1", session_id="s1"
        )
        assert len(events) == 1
        assert events[0]["action_taken"] == "halt"

    @pytest.mark.asyncio
    async def test_risk_score_below_threshold_no_trigger(self) -> None:
        from eval.circuit_breaker_engine import CircuitBreakerEngine

        engine = CircuitBreakerEngine(redis_client=AsyncMock(), db_session_factory=None)
        engine._rules_cache = [
            {
                "rule_id": "r-risk",
                "rule_name": "aispm-risk",
                "trigger_type": "risk_score_threshold",
                "condition": {"max_risk_score": 700.0},
                "action": "halt",
                "alert_channels": [],
                "enabled": True,
            }
        ]
        engine._rules_cache_ts = 99999999.0

        events = await engine.evaluate_risk_score(
            agent_id="reader", risk_score=200.0, trace_id="t1", session_id="s1"
        )
        assert len(events) == 0
