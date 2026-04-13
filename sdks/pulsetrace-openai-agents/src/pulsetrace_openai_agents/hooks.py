from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from pulsetrace_core.context import TraceContext
from pulsetrace_core.exporter import SpanExporter
from pulsetrace_core.models import AgentNode, Span

_FRAMEWORK: Literal["openai-agents"] = "openai-agents"


class OpenAIAgentsTracer:
    """
    SpanEmitter implementation for the OpenAI Agents SDK.

    Hooks into:
    - on_agent_start / on_agent_end → llm_call spans per agent Runner step
    - on_message → handoff spans for agent-to-agent routing events
    - on_tool_call → tool_call spans for function/tool invocations
    - record_llm_response() helper → llm_call span with model/token data
    """

    def __init__(
        self,
        exporter: SpanExporter,
        session_id: uuid.UUID | None = None,
    ) -> None:
        self._exporter = exporter
        self._session_id = session_id or uuid.uuid4()
        self._active_spans: dict[str, tuple[Span, TraceContext]] = {}

    def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None:
        """Called when an OpenAI Agents SDK runner step begins."""
        span = Span(
            span_id=ctx.span_id,
            trace_id=ctx.trace_id,
            parent_span_id=ctx.parent_span_id,
            session_id=ctx.session_id,
            agent_id=agent.agent_id,
            agent_name=agent.agent_name,
            agent_role=agent.agent_role,
            framework=_FRAMEWORK,
            operation_type="llm_call",
            start_time=datetime.now(tz=UTC),
        )
        self._active_spans[agent.agent_id] = (span, ctx)

    def on_message(self, ctx: TraceContext, msg: dict[str, object]) -> None:
        """
        Called for agent messages and handoff events.

        When msg["event"] == "handoff", emits a handoff span with source/target
        agent IDs captured in the span fields.
        """
        event = str(msg.get("event", "message_send"))
        _op_map: dict[
            str,
            Literal[
                "message_send",
                "message_receive",
                "handoff",
                "tool_call",
                "subagent_invocation",
                "state_update",
                "decision",
            ],
        ] = {
            "message_send": "message_send",
            "message_receive": "message_receive",
            "handoff": "handoff",
            "tool_call": "tool_call",
            "subagent_invocation": "subagent_invocation",
            "state_update": "state_update",
            "decision": "decision",
        }
        op = _op_map.get(event, "message_send")
        span = Span(
            span_id=uuid.uuid4(),
            trace_id=ctx.trace_id,
            parent_span_id=ctx.span_id,
            session_id=ctx.session_id,
            agent_id=str(msg.get("source_agent_id", "unknown")),
            agent_name=str(msg.get("source_agent_id", "unknown")),
            framework=_FRAMEWORK,
            operation_type=op,
            start_time=datetime.now(tz=UTC),
            end_time=datetime.now(tz=UTC),
            otel_attributes={
                "pt.handoff.target": str(msg.get("target_agent_id", "")),
                "pt.message.content": str(msg.get("content", "")),
            },
        )
        span.duration_ms = 0.0
        self._exporter.export(span)

    def on_tool_call(self, ctx: TraceContext, span: Span) -> None:
        """Called when an agent executes a tool/function."""
        self._exporter.export(span)

    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None:
        """Called when an OpenAI Agents SDK runner step completes."""
        entry = self._active_spans.pop(agent.agent_id, None)
        if entry is None:
            return
        active_span, _ = entry
        active_span.end_time = datetime.now(tz=UTC)
        active_span.duration_ms = (
            active_span.end_time - active_span.start_time
        ).total_seconds() * 1000
        self._exporter.export(active_span)

    def record_llm_response(
        self,
        ctx: TraceContext,
        agent_id: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float | None = None,
    ) -> None:
        """
        Manually record an LLM API response with model and token counts.

        Call this after a Runner.run() step completes to capture token usage
        from the OpenAI API response object.
        """
        span = Span(
            span_id=uuid.uuid4(),
            trace_id=ctx.trace_id,
            parent_span_id=ctx.span_id,
            session_id=ctx.session_id,
            agent_id=agent_id,
            agent_name=agent_id,
            framework=_FRAMEWORK,
            operation_type="llm_call",
            start_time=datetime.now(tz=UTC),
            end_time=datetime.now(tz=UTC),
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
        )
        span.duration_ms = 0.0
        self._exporter.export(span)
