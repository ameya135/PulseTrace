from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pulsetrace_core.models import (
    AgentGraph,
    EvaluationResult,
    Span,
)
from pydantic import ValidationError


def now() -> datetime:
    return datetime.now(tz=UTC)


class TestSpan:
    def test_minimal_valid_span(self) -> None:
        span = Span(
            span_id=uuid4(),
            trace_id=uuid4(),
            session_id=uuid4(),
            agent_id="agent-1",
            agent_name="PlannerAgent",
            framework="langgraph",
            operation_type="llm_call",
            start_time=now(),
        )
        assert span.status == "ok"
        assert span.input_payload is None
        assert span.otel_attributes == {}

    def test_invalid_framework_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Span(
                span_id=uuid4(),
                trace_id=uuid4(),
                session_id=uuid4(),
                agent_id="a",
                agent_name="A",
                framework="invalid_framework",  # type: ignore[arg-type]
                operation_type="llm_call",
                start_time=now(),
            )

    def test_invalid_operation_type_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Span(
                span_id=uuid4(),
                trace_id=uuid4(),
                session_id=uuid4(),
                agent_id="a",
                agent_name="A",
                framework="langgraph",
                operation_type="unknown_op",  # type: ignore[arg-type]
                start_time=now(),
            )

    def test_serialization_roundtrip(self) -> None:
        span = Span(
            span_id=uuid4(),
            trace_id=uuid4(),
            session_id=uuid4(),
            agent_id="a",
            agent_name="A",
            framework="crewai",
            operation_type="tool_call",
            start_time=now(),
            input_tokens=100,
            output_tokens=50,
            cost_usd=0.003,
        )
        data = span.model_dump()
        restored = Span.model_validate(data)
        assert restored.span_id == span.span_id
        assert restored.cost_usd == span.cost_usd

    def test_subagent_invocation_operation_type_is_valid(self) -> None:
        span = Span(
            span_id=uuid4(),
            trace_id=uuid4(),
            session_id=uuid4(),
            agent_id="supervisor",
            agent_name="Supervisor",
            framework="langgraph",
            operation_type="subagent_invocation",
            start_time=now(),
            otel_attributes={
                "pt.tool.is_agent": True,
                "pt.subagent.id": "research_lead",
                "pt.subagent.framework": "langgraph",
            },
        )
        assert span.operation_type == "subagent_invocation"
        assert span.otel_attributes["pt.subagent.id"] == "research_lead"

    def test_negative_duration_rejected(self) -> None:
        with pytest.raises(ValidationError):
            Span(
                span_id=uuid4(),
                trace_id=uuid4(),
                session_id=uuid4(),
                agent_id="a",
                agent_name="A",
                framework="langgraph",
                operation_type="llm_call",
                start_time=now(),
                duration_ms=-100.0,
            )


class TestEvaluationResult:
    def test_tier_used_must_be_1_2_or_3(self) -> None:
        with pytest.raises(ValidationError):
            EvaluationResult(
                result_id=uuid4(),
                span_id=uuid4(),
                trace_id=uuid4(),
                evaluation_type="loop_topological",
                tier_used=5,  # type: ignore[arg-type]  # invalid
                score=0.8,
                confidence=0.9,
                verdict="pass",
                timestamp=now(),
            )

    def test_llm_call_made_defaults_false(self) -> None:
        result = EvaluationResult(
            result_id=uuid4(),
            span_id=uuid4(),
            trace_id=uuid4(),
            evaluation_type="cost_anomaly",
            tier_used=1,
            score=0.0,
            confidence=1.0,
            verdict="warn",
            timestamp=now(),
        )
        assert result.llm_call_made is False

    def test_score_must_be_between_0_and_1(self) -> None:
        with pytest.raises(ValidationError):
            EvaluationResult(
                result_id=uuid4(),
                span_id=uuid4(),
                trace_id=uuid4(),
                evaluation_type="loop_topological",
                tier_used=1,
                score=1.5,  # invalid
                confidence=0.9,
                verdict="pass",
                timestamp=now(),
            )


class TestAgentGraph:
    def test_cycle_detection_fields(self) -> None:
        graph = AgentGraph(
            graph_id=uuid4(),
            session_id=uuid4(),
            trace_id=uuid4(),
            has_cycle=True,
            cycle_paths=[["agent-a", "agent-b", "agent-a"]],
            last_updated=now(),
        )
        assert graph.has_cycle is True
        assert len(graph.cycle_paths) == 1
