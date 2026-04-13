from __future__ import annotations

from unittest.mock import MagicMock
from uuid import uuid4

from pulsetrace_core.context import TraceContext
from pulsetrace_langgraph import LangGraphTracer

from agent_tests.instrumentation import (
    build_langgraph_agent_callback_handler,
    wrap_agent_as_tool,
)


def test_wrap_agent_as_tool_emits_subagent_invocation_span() -> None:
    exporter = MagicMock()
    tracer = LangGraphTracer(exporter=exporter)
    workflow_ctx = TraceContext()

    def invoke_subagent(topic: str) -> str:
        return f"researched: {topic}"

    wrapped = wrap_agent_as_tool(
        invoke_subagent,
        tracer,
        workflow_ctx,
        caller_agent_id="top_supervisor",
        caller_agent_name="TopSupervisor",
        subagent_id="research_lead",
        subagent_name="ResearchLead",
        subagent_framework="langgraph",
    )

    result = wrapped("renewable energy")

    assert result == "researched: renewable energy"
    span = exporter.export.call_args[0][0]
    assert span.operation_type == "subagent_invocation"
    assert span.agent_id == "top_supervisor"
    assert span.otel_attributes["pt.tool.is_agent"] is True
    assert span.otel_attributes["pt.subagent.id"] == "research_lead"
    assert span.otel_attributes["pt.subagent.framework"] == "langgraph"


def test_subagent_invocation_becomes_parent_for_nested_agent_spans() -> None:
    exporter = MagicMock()
    tracer = LangGraphTracer(exporter=exporter)
    workflow_ctx = TraceContext()
    callback = build_langgraph_agent_callback_handler(
        tracer,
        workflow_ctx,
        graph_agent_ids=frozenset({"research_lead"}),
    )

    def invoke_subagent() -> dict[str, str]:
        run_id = uuid4()
        callback.on_chain_start(
            serialized={"name": "research_lead"},
            inputs={},
            run_id=run_id,
        )
        callback.on_chain_end(outputs={"ok": True}, run_id=run_id)
        return {"ok": "yes"}

    wrapped = wrap_agent_as_tool(
        invoke_subagent,
        tracer,
        workflow_ctx,
        caller_agent_id="top_supervisor",
        caller_agent_name="TopSupervisor",
        subagent_id="research_lead",
        subagent_name="ResearchLead",
        subagent_framework="langgraph",
    )

    wrapped()

    exported_spans = [call.args[0] for call in exporter.export.call_args_list]
    llm_span = next(span for span in exported_spans if span.operation_type == "llm_call")
    invocation_span = next(
        span for span in exported_spans if span.operation_type == "subagent_invocation"
    )

    assert llm_span.parent_span_id == invocation_span.span_id
