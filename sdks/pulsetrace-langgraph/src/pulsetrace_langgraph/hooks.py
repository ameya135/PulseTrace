from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pulsetrace_core.context import TraceContext
from pulsetrace_core.exporter import SpanExporter
from pulsetrace_core.models import AgentNode, Span


class LangGraphTracer:
    """
    SpanEmitter implementation for LangGraph StateGraph/AsyncStateGraph.

    Follows the hook design from Docs/spikes/langgraph-callback-depth.md:
    - Primary source: AsyncCallbackHandler-style (on_chain_start/end map to on_agent_start/end)
    - Trace IDs sourced from LangGraph's native run_id (not required from state)
    - No state modification required

    Usage:
        from pulsetrace_langgraph import LangGraphTracer
        from pulsetrace_core.exporter import BatchExporter, OTLPHTTPExporter

        tracer = LangGraphTracer(exporter=BatchExporter(OTLPHTTPExporter()))
    """

    def __init__(
        self,
        exporter: SpanExporter,
        session_id: uuid.UUID | None = None,
    ) -> None:
        self._exporter = exporter
        self._session_id = session_id or uuid.uuid4()
        self._active_spans: dict[str, tuple[Span, TraceContext]] = {}

    def on_agent_start(
        self,
        ctx: TraceContext,
        agent: AgentNode,
        *,
        span_key: str | None = None,
    ) -> None:
        """Called when a LangGraph node begins execution (maps to on_chain_start).

        ``span_key`` disambiguates nested or repeated runs of the same ``agent_id`` (e.g. LangChain
        ``run_id``). When omitted, ``agent.agent_id`` is used (single-flight per agent id).
        """
        key = span_key if span_key is not None else agent.agent_id
        span = Span(
            span_id=ctx.span_id,
            trace_id=ctx.trace_id,
            parent_span_id=ctx.parent_span_id,
            session_id=ctx.session_id,
            agent_id=agent.agent_id,
            agent_name=agent.agent_name,
            agent_role=agent.agent_role,
            framework="langgraph",
            operation_type="llm_call",
            start_time=datetime.now(tz=UTC),
        )
        self._active_spans[key] = (span, ctx)

    def on_message(self, ctx: TraceContext, msg: dict[str, object]) -> None:
        """Called for inter-node messages / handoffs."""
        span = Span(
            span_id=uuid.uuid4(),
            trace_id=ctx.trace_id,
            parent_span_id=ctx.span_id,
            session_id=ctx.session_id,
            agent_id=str(msg.get("source_agent_id", "unknown")),
            agent_name=str(msg.get("source_agent_id", "unknown")),
            framework="langgraph",
            operation_type="handoff",
            start_time=datetime.now(tz=UTC),
            end_time=datetime.now(tz=UTC),
            otel_attributes={
                "pt.handoff.target": str(msg.get("target_agent_id", "")),
            },
        )
        span.duration_ms = 0.0
        self._exporter.export(span)

    def on_tool_call(self, ctx: TraceContext, span: Span) -> None:
        """Called for tool invocations within a node."""
        span.framework = "langgraph"
        self._exporter.export(span)

    def on_state_update(
        self,
        ctx: TraceContext,
        agent: AgentNode,
        *,
        summary: str | None = None,
        state_keys: list[str] | None = None,
    ) -> None:
        """Emit a ``state_update`` span when graph state changes (optional hook)."""
        span = Span(
            span_id=uuid.uuid4(),
            trace_id=ctx.trace_id,
            parent_span_id=ctx.span_id,
            session_id=ctx.session_id,
            agent_id=agent.agent_id,
            agent_name=agent.agent_name,
            agent_role=agent.agent_role,
            framework="langgraph",
            operation_type="state_update",
            start_time=datetime.now(tz=UTC),
            end_time=datetime.now(tz=UTC),
            duration_ms=0.0,
            otel_attributes={
                "pt.state.summary": summary or "",
                "pt.state.keys": ",".join(state_keys or []),
            },
        )
        self._exporter.export(span)

    def on_agent_end(
        self,
        ctx: TraceContext,
        agent: AgentNode,
        *,
        span_key: str | None = None,
        error: BaseException | None = None,
    ) -> None:
        """Called when a LangGraph node finishes (maps to on_chain_end / on_chain_error)."""
        key = span_key if span_key is not None else agent.agent_id
        entry = self._active_spans.pop(key, None)
        if entry is None:
            return
        span, _ = entry
        span.end_time = datetime.now(tz=UTC)
        span.duration_ms = (span.end_time - span.start_time).total_seconds() * 1000
        if error is not None:
            span.status = "error"
            span.error_message = str(error)
        self._exporter.export(span)
