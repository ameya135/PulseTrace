from __future__ import annotations

import sys
from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

# Mock AutoGen so tests run without it installed
autogen_mock = MagicMock()
sys.modules.setdefault("autogen", autogen_mock)

from pulsetrace_autogen.hooks import AutoGenTracer  # noqa: E402
from pulsetrace_core.context import TraceContext  # noqa: E402
from pulsetrace_core.models import AgentNode, Span  # noqa: E402
from pulsetrace_core.plugin import SpanEmitter  # noqa: E402


class TestAutoGenTracer:
    def test_implements_span_emitter_protocol(self) -> None:
        tracer = AutoGenTracer(exporter=MagicMock())
        assert isinstance(tracer, SpanEmitter)

    def test_message_send_emits_span(self) -> None:
        exporter = MagicMock()
        tracer = AutoGenTracer(exporter=exporter)
        ctx = TraceContext()
        tracer.on_message(
            ctx,
            {
                "event": "message_send",
                "source_agent_id": "alice",
                "target_agent_id": "bob",
                "content": "Hello Bob",
            },
        )
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "message_send"
        assert span.agent_id == "alice"

    def test_groupchat_routing_emits_handoff(self) -> None:
        exporter = MagicMock()
        tracer = AutoGenTracer(exporter=exporter)
        ctx = TraceContext()
        tracer.on_message(
            ctx,
            {
                "event": "handoff",
                "source_agent_id": "manager",
                "target_agent_id": "researcher",
                "content": "Research this topic",
            },
        )
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "handoff"

    def test_user_proxy_tool_execution_captured(self) -> None:
        exporter = MagicMock()
        tracer = AutoGenTracer(exporter=exporter)
        ctx = TraceContext()
        tool_span = Span(
            span_id=uuid4(),
            trace_id=ctx.trace_id,
            session_id=ctx.session_id,
            agent_id="user_proxy",
            agent_name="UserProxy",
            framework="autogen",
            operation_type="tool_call",
            start_time=datetime.now(tz=UTC),
            otel_attributes={"pt.tool.name": "python_repl"},
        )
        tracer.on_tool_call(ctx, tool_span)
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "tool_call"
        assert span.otel_attributes.get("pt.tool.name") == "python_repl"

    def test_llm_call_captures_token_counts(self) -> None:
        exporter = MagicMock()
        tracer = AutoGenTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="alice", agent_name="Alice", framework="autogen")
        tracer.on_agent_start(ctx, node)
        tracer.record_llm_call(
            agent_id="alice",
            ctx=ctx,
            model="gpt-4o",
            input_tokens=200,
            output_tokens=100,
        )
        calls = [c[0][0] for c in exporter.export.call_args_list]
        llm_spans = [s for s in calls if s.operation_type == "llm_call"]
        assert len(llm_spans) == 1
        assert llm_spans[0].input_tokens == 200
        assert llm_spans[0].model == "gpt-4o"
