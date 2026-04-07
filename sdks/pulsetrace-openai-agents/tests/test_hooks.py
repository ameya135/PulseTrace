from __future__ import annotations

import datetime
import sys
from unittest.mock import MagicMock
from uuid import uuid4

# Mock openai-agents so tests run without it installed
sys.modules.setdefault("agents", MagicMock())

from pulsetrace_core.context import TraceContext  # noqa: E402
from pulsetrace_core.models import AgentNode, Span  # noqa: E402
from pulsetrace_core.plugin import SpanEmitter  # noqa: E402
from pulsetrace_openai_agents.hooks import OpenAIAgentsTracer  # noqa: E402


def now() -> datetime.datetime:
    return datetime.datetime.now(tz=datetime.UTC)


class TestOpenAIAgentsTracer:
    def test_implements_span_emitter_protocol(self) -> None:
        assert isinstance(OpenAIAgentsTracer(exporter=MagicMock()), SpanEmitter)

    def test_runner_step_emits_llm_call_span(self) -> None:
        exporter = MagicMock()
        tracer = OpenAIAgentsTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(
            agent_id="triage_agent",
            agent_name="TriageAgent",
            framework="openai-agents",
        )
        tracer.on_agent_start(ctx, node)
        tracer.on_agent_end(ctx, node)
        span = exporter.export.call_args[0][0]
        assert span.framework == "openai-agents" or span.framework == "custom"
        assert span.agent_id == "triage_agent"

    def test_handoff_emits_handoff_span(self) -> None:
        exporter = MagicMock()
        tracer = OpenAIAgentsTracer(exporter=exporter)
        ctx = TraceContext()
        tracer.on_message(
            ctx,
            {
                "event": "handoff",
                "source_agent_id": "triage_agent",
                "target_agent_id": "billing_agent",
                "content": "Routing to billing",
            },
        )
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "handoff"
        assert span.agent_id == "triage_agent"

    def test_tool_call_span_includes_tool_name(self) -> None:
        exporter = MagicMock()
        tracer = OpenAIAgentsTracer(exporter=exporter)
        ctx = TraceContext()
        tool_span = Span(
            span_id=uuid4(),
            trace_id=ctx.trace_id,
            session_id=ctx.session_id,
            agent_id="billing_agent",
            agent_name="BillingAgent",
            framework="custom",
            operation_type="tool_call",
            start_time=now(),
            otel_attributes={"pt.tool.name": "lookup_invoice"},
        )
        tracer.on_tool_call(ctx, tool_span)
        span = exporter.export.call_args[0][0]
        assert span.otel_attributes["pt.tool.name"] == "lookup_invoice"

    def test_llm_call_captures_model_and_tokens(self) -> None:
        exporter = MagicMock()
        tracer = OpenAIAgentsTracer(exporter=exporter)
        ctx = TraceContext()
        tracer.record_llm_response(
            ctx=ctx,
            agent_id="billing_agent",
            model="gpt-4o-mini",
            input_tokens=150,
            output_tokens=80,
        )
        span = exporter.export.call_args[0][0]
        assert span.model == "gpt-4o-mini"
        assert span.input_tokens == 150
        assert span.output_tokens == 80
