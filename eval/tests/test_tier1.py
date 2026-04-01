from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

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


class TestSchemaValidator:
    def test_valid_span_passes(self) -> None:
        from eval.tier1.schema_validator import SchemaValidator

        span = make_span()
        result = SchemaValidator().evaluate(span)
        assert result.verdict == "pass"
        assert result.tier_used == 1
        assert result.llm_call_made is False

    def test_error_span_produces_warn(self) -> None:
        from eval.tier1.schema_validator import SchemaValidator

        span = make_span(status="error", error_message="Timeout")
        result = SchemaValidator().evaluate(span)
        assert result.verdict in ("warn", "fail")

    def test_score_is_float_between_0_and_1(self) -> None:
        from eval.tier1.schema_validator import SchemaValidator

        span = make_span()
        result = SchemaValidator().evaluate(span)
        assert 0.0 <= result.score <= 1.0


class TestTokenStatsEvaluator:
    def test_normal_tokens_pass(self) -> None:
        from eval.tier1.token_stats import TokenStatsEvaluator

        evaluator = TokenStatsEvaluator()
        for _ in range(10):
            evaluator.update("agent-1", input_tokens=100, output_tokens=50)
        result = evaluator.evaluate(
            make_span(agent_id="agent-1", input_tokens=105, output_tokens=48)
        )
        assert result.verdict == "pass"

    def test_anomalous_tokens_trigger_warn(self) -> None:
        from eval.tier1.token_stats import TokenStatsEvaluator

        evaluator = TokenStatsEvaluator()
        for _ in range(20):
            evaluator.update("agent-1", input_tokens=100, output_tokens=50)
        result = evaluator.evaluate(
            make_span(agent_id="agent-1", input_tokens=10000, output_tokens=5000)
        )
        assert result.verdict in ("warn", "fail")

    def test_insufficient_history_passes(self) -> None:
        from eval.tier1.token_stats import TokenStatsEvaluator

        evaluator = TokenStatsEvaluator()
        result = evaluator.evaluate(make_span(agent_id="new-agent", input_tokens=100))
        assert result.verdict == "pass"


class TestIsolationForest:
    def test_normal_trace_passes(self) -> None:
        from eval.tier1.isolation_forest import IsolationForestEvaluator

        evaluator = IsolationForestEvaluator()
        for _ in range(50):
            evaluator.fit_one({"cost": 0.01, "tokens": 100, "duration": 200})
        result = evaluator.evaluate(make_span(cost_usd=0.01, input_tokens=100))
        assert result.verdict in ("pass", "warn")

    def test_outlier_trace_flagged(self) -> None:
        from eval.tier1.isolation_forest import IsolationForestEvaluator

        evaluator = IsolationForestEvaluator()
        for _ in range(50):
            evaluator.fit_one({"cost": 0.01, "tokens": 100, "duration": 200})
        result = evaluator.evaluate(make_span(cost_usd=100.0, input_tokens=100000))
        assert result.verdict in ("warn", "fail")
