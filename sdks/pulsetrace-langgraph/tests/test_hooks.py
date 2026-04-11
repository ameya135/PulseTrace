import sys
from unittest.mock import MagicMock
from uuid import uuid4

# Mock LangGraph so tests run without it installed
langgraph_mock = MagicMock()
sys.modules.setdefault("langgraph", langgraph_mock)
sys.modules.setdefault("langgraph.graph", langgraph_mock.graph)

from pulsetrace_core.context import TraceContext  # noqa: E402
from pulsetrace_core.models import AgentNode  # noqa: E402
from pulsetrace_core.plugin import SpanEmitter  # noqa: E402
from pulsetrace_langgraph.hooks import LangGraphTracer  # noqa: E402


class TestLangGraphTracer:
    def test_implements_span_emitter_protocol(self) -> None:
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter, session_id=uuid4())
        assert isinstance(tracer, SpanEmitter)

    def test_on_agent_start_creates_pending_span(self) -> None:
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="planner", agent_name="PlannerNode", framework="langgraph")
        tracer.on_agent_start(ctx, node)
        # span created but not exported yet (waiting for on_agent_end)
        assert "planner" in tracer._active_spans

    def test_on_agent_end_exports_span(self) -> None:
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="planner", agent_name="PlannerNode", framework="langgraph")
        tracer.on_agent_start(ctx, node)
        tracer.on_agent_end(ctx, node)
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.framework == "langgraph"
        assert span.agent_id == "planner"

    def test_handoff_edge_emitted_on_message(self) -> None:
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter)
        ctx = TraceContext()
        msg: dict[str, object] = {
            "source_agent_id": "planner",
            "target_agent_id": "executor",
            "content": "Go do the thing",
        }
        tracer.on_message(ctx, msg)
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "handoff"

    def test_span_key_allows_same_agent_id_twice(self) -> None:
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="worker", agent_name="Worker", framework="langgraph")
        c1 = ctx.child()
        c2 = ctx.child()
        tracer.on_agent_start(c1, node, span_key="run-a")
        tracer.on_agent_start(c2, node, span_key="run-b")
        assert "run-a" in tracer._active_spans and "run-b" in tracer._active_spans
        tracer.on_agent_end(ctx, node, span_key="run-a")
        tracer.on_agent_end(ctx, node, span_key="run-b")
        assert exporter.export.call_count == 2

    def test_on_agent_end_marks_error(self) -> None:
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="worker", agent_name="Worker", framework="langgraph")
        tracer.on_agent_start(ctx, node)
        tracer.on_agent_end(ctx, node, error=RuntimeError("boom"))
        span = exporter.export.call_args[0][0]
        assert span.status == "error"
        assert span.error_message == "boom"
