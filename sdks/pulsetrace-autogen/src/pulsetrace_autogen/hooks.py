from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pulsetrace_core.context import TraceContext
from pulsetrace_core.exporter import SpanExporter
from pulsetrace_core.models import AgentNode, Span

_EVENT_TO_OP: dict[str, str] = {
    "message_send": "message_send",
    "message_receive": "message_receive",
    "handoff": "handoff",
    "tool_call": "tool_call",
    "subagent_invocation": "subagent_invocation",
    "state_update": "state_update",
}


class AutoGenTracer:
    """
    SpanEmitter implementation for AutoGen ConversableAgent / GroupChat.

    Hooks into:
    - register_reply() on ConversableAgent → message_send/receive spans
    - GroupChatManager post-message → handoff spans
    - UserProxyAgent tool execution → tool_call spans
    - record_llm_call() helper → LLM token spans (call manually after reply)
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
        """Called when a ConversableAgent begins processing."""
        span = Span(
            span_id=ctx.span_id,
            trace_id=ctx.trace_id,
            parent_span_id=ctx.parent_span_id,
            session_id=ctx.session_id,
            agent_id=agent.agent_id,
            agent_name=agent.agent_name,
            agent_role=agent.agent_role,
            framework="autogen",
            operation_type="llm_call",
            start_time=datetime.now(tz=UTC),
        )
        self._active_spans[agent.agent_id] = (span, ctx)

    def on_message(self, ctx: TraceContext, msg: dict[str, object]) -> None:
        """Called for agent-to-agent messages and GroupChat routing decisions."""
        event = str(msg.get("event", "message_send"))
        op = _EVENT_TO_OP.get(event, "message_send")
        span = Span(
            span_id=uuid.uuid4(),
            trace_id=ctx.trace_id,
            parent_span_id=ctx.span_id,
            session_id=ctx.session_id,
            agent_id=str(msg.get("source_agent_id", "unknown")),
            agent_name=str(msg.get("source_agent_id", "unknown")),
            framework="autogen",
            operation_type=op,  # type: ignore[arg-type]
            start_time=datetime.now(tz=UTC),
            end_time=datetime.now(tz=UTC),
            otel_attributes={
                "pt.handoff.target": str(msg.get("target_agent_id", "")),
            },
        )
        span.duration_ms = 0.0
        self._exporter.export(span)

    def on_tool_call(self, ctx: TraceContext, span: Span) -> None:
        """Called when UserProxyAgent executes a tool."""
        self._exporter.export(span)

    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None:
        """Called when a ConversableAgent finishes processing."""
        entry = self._active_spans.pop(agent.agent_id, None)
        if entry is None:
            return
        active_span, _ = entry
        active_span.end_time = datetime.now(tz=UTC)
        active_span.duration_ms = (
            active_span.end_time - active_span.start_time
        ).total_seconds() * 1000
        self._exporter.export(active_span)

    def record_llm_call(
        self,
        agent_id: str,
        ctx: TraceContext,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float | None = None,
    ) -> None:
        """
        Manually record an LLM API call with token counts.
        Call this after AutoGen completes a reply() to capture token usage.
        """
        span = Span(
            span_id=uuid.uuid4(),
            trace_id=ctx.trace_id,
            parent_span_id=ctx.span_id,
            session_id=ctx.session_id,
            agent_id=agent_id,
            agent_name=agent_id,
            framework="autogen",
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
