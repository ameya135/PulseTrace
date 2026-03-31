from __future__ import annotations

import datetime
import sys
from unittest.mock import MagicMock
from uuid import uuid4

# Mock crewai so tests run without it installed
sys.modules.setdefault("crewai", MagicMock())

from pulsetrace_core.context import TraceContext  # noqa: E402
from pulsetrace_core.models import AgentNode, Span  # noqa: E402
from pulsetrace_core.plugin import SpanEmitter  # noqa: E402
from pulsetrace_crewai.hooks import CrewAITracer  # noqa: E402


class TestCrewAITracer:
    def test_implements_span_emitter_protocol(self) -> None:
        assert isinstance(CrewAITracer(exporter=MagicMock()), SpanEmitter)

    def test_task_lifecycle_emits_llm_call_span(self) -> None:
        exporter = MagicMock()
        tracer = CrewAITracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(
            agent_id="researcher",
            agent_name="Researcher",
            agent_role="researcher",
            framework="crewai",
        )
        tracer.on_agent_start(ctx, node)
        tracer.on_agent_end(ctx, node)
        span = exporter.export.call_args[0][0]
        assert span.framework == "crewai"
        assert span.agent_role == "researcher"

    def test_crew_kickoff_emits_decision_span(self) -> None:
        exporter = MagicMock()
        tracer = CrewAITracer(exporter=exporter)
        ctx = TraceContext()
        tracer.on_crew_kickoff(ctx, workflow_name="ContentCreationCrew")
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "decision"
        assert span.otel_attributes.get("pt.workflow.name") == "ContentCreationCrew"

    def test_tool_call_emits_tool_span_with_name(self) -> None:
        exporter = MagicMock()
        tracer = CrewAITracer(exporter=exporter)
        ctx = TraceContext()
        tool_span = Span(
            span_id=uuid4(),
            trace_id=ctx.trace_id,
            session_id=ctx.session_id,
            agent_id="researcher",
            agent_name="Researcher",
            framework="crewai",
            operation_type="tool_call",
            start_time=datetime.datetime.now(tz=datetime.UTC),
            otel_attributes={"pt.tool.name": "web_search"},
        )
        tracer.on_tool_call(ctx, tool_span)
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "tool_call"
        assert span.otel_attributes["pt.tool.name"] == "web_search"
