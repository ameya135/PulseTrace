"""PulseTrace bridge for high-level LangGraph APIs (supervisor / swarm / create_agent)."""

from __future__ import annotations

import functools
import re
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any, TypeVar
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode, Span
from pulsetrace_langgraph import LangGraphTracer

F = TypeVar("F", bound=Callable[..., Any])
_ACTIVE_PARENT_CTX: ContextVar[TraceContext | None] = ContextVar(
    "pulsetrace_active_parent_ctx",
    default=None,
)


def _resolve_parent_ctx(default_ctx: TraceContext) -> TraceContext:
    return _ACTIVE_PARENT_CTX.get() or default_ctx


def wrap_tool_function(
    fn: F,
    tracer: LangGraphTracer,
    workflow_ctx: TraceContext,
    *,
    agent_id: str,
    agent_name: str,
    tool_name: str | None = None,
) -> F:
    """
    Wrap a plain Python tool callable so each invocation emits a ``tool_call`` span.

    Keeps ``trace_id`` / ``session_id`` aligned with ``workflow_ctx``.
    """

    name = tool_name or getattr(fn, "__name__", "tool")

    @functools.wraps(fn)
    def inner(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        parent_ctx = _resolve_parent_ctx(workflow_ctx)
        tctx = parent_ctx.child()
        start = datetime.now(tz=UTC)
        status: str = "ok"
        err: str | None = None
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001 — surface tool failures in spans
            status = "error"
            err = str(e)
            raise
        finally:
            end = datetime.now(tz=UTC)
            duration_ms = (end - start).total_seconds() * 1000.0
            span = Span(
                span_id=tctx.span_id,
                trace_id=tctx.trace_id,
                parent_span_id=parent_ctx.span_id,
                session_id=tctx.session_id,
                agent_id=agent_id,
                agent_name=agent_name,
                agent_role="tool",
                framework="langgraph",
                operation_type="tool_call",
                start_time=start,
                end_time=end,
                duration_ms=duration_ms,
                status=status if status == "ok" else "error",
                error_message=err,
                otel_attributes={
                    "pt.operation.type": "tool_call",
                    "pt.tool.name": name,
                    "pt.tool.args_repr": repr((args, kwargs))[:2000],
                },
            )
            tracer.on_tool_call(tctx, span)

    return inner  # type: ignore[return-value]


def wrap_agent_as_tool(
    fn: F,
    tracer: LangGraphTracer,
    workflow_ctx: TraceContext,
    *,
    caller_agent_id: str,
    caller_agent_name: str,
    subagent_id: str,
    subagent_name: str,
    subagent_framework: str = "langgraph",
    tool_name: str | None = None,
) -> F:
    """
    Wrap an agent/subgraph callable used as a tool.

    Emits a ``subagent_invocation`` span on the caller and makes that span the
    active parent context so nested agent spans hang beneath it.
    """

    name = tool_name or subagent_name

    @functools.wraps(fn)
    def inner(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        parent_ctx = _resolve_parent_ctx(workflow_ctx)
        tctx = parent_ctx.child()
        start = datetime.now(tz=UTC)
        status: str = "ok"
        err: str | None = None
        token = _ACTIVE_PARENT_CTX.set(tctx)
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            status = "error"
            err = str(e)
            raise
        finally:
            _ACTIVE_PARENT_CTX.reset(token)
            end = datetime.now(tz=UTC)
            duration_ms = (end - start).total_seconds() * 1000.0
            span = Span(
                span_id=tctx.span_id,
                trace_id=tctx.trace_id,
                parent_span_id=parent_ctx.span_id,
                session_id=tctx.session_id,
                agent_id=caller_agent_id,
                agent_name=caller_agent_name,
                agent_role="tool",
                framework="langgraph",
                operation_type="subagent_invocation",
                start_time=start,
                end_time=end,
                duration_ms=duration_ms,
                status=status if status == "ok" else "error",
                error_message=err,
                otel_attributes={
                    "pt.operation.type": "subagent_invocation",
                    "pt.tool.name": name,
                    "pt.tool.args_repr": repr((args, kwargs))[:2000],
                    "pt.tool.is_agent": True,
                    "pt.subagent.id": subagent_id,
                    "pt.subagent.name": subagent_name,
                    "pt.subagent.framework": subagent_framework,
                    "pt.handoff.target": subagent_id,
                },
            )
            tracer.on_tool_call(tctx, span)

    return inner  # type: ignore[return-value]


_HANDOFF_NAME = re.compile(r"transfer_to_([a-zA-Z0-9_]+)")


def _resolve_chain_node_name(
    serialized: dict[str, Any] | None,
    metadata: dict[str, Any] | None,
) -> str | None:
    """Best-effort node label from LangChain ``serialized`` / LangGraph callback ``metadata``."""
    md = metadata or {}
    node = md.get("langgraph_node")
    if isinstance(node, str) and node.strip():
        return node.strip()
    ser = serialized or {}
    name = ser.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    rid = ser.get("id")
    if isinstance(rid, str) and rid.strip():
        return rid.strip()
    if isinstance(rid, list) and rid:
        last = rid[-1]
        if isinstance(last, str) and last.strip():
            return last.strip()
    return None


def _message_agent_label(msg: object) -> str | None:
    """Agent id for an assistant message (swarm / multi-agent)."""
    name = getattr(msg, "name", None)
    if isinstance(name, str) and name.strip():
        return name.strip()
    rm = getattr(msg, "response_metadata", None)
    if isinstance(rm, dict):
        for key in ("agent_name", "langgraph_node", "node"):
            v = rm.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


def _handoff_edges_from_messages(messages: Sequence[Any]) -> list[tuple[str, str, str]]:
    """Return ``(source_agent_id, tool_name, target_slug)`` for each handoff tool call."""
    edges: list[tuple[str, str, str]] = []
    last_agent: str | None = None

    for m in messages:
        if not isinstance(m, AIMessage):
            continue
        agent_for_turn = _message_agent_label(m) or last_agent
        tool_calls = getattr(m, "tool_calls", None) or []
        for tc in tool_calls:
            if isinstance(tc, dict):
                name = str(tc.get("name", ""))
            else:
                name = str(getattr(tc, "name", "") or "")
            if not name:
                continue
            lower = name.lower()
            if "handoff" in lower or lower.startswith("transfer_to"):
                m2 = _HANDOFF_NAME.match(name)
                target = m2.group(1) if m2 else ""
                src = agent_for_turn or "unknown"
                edges.append((src, name, target or name))
        upd = _message_agent_label(m)
        if upd:
            last_agent = upd
        elif agent_for_turn:
            last_agent = agent_for_turn
    return edges


class PulseTraceLangGraphAgentCallbackHandler(BaseCallbackHandler):
    """
    LangChain/LangGraph callback: one ``llm_call`` span per matching graph agent node.

    Use ``graph_agent_ids`` to restrict spans to known swarm/supervisor agent names and avoid
    noise from internal runnables (e.g. ``RunnableSequence``).
    """

    def __init__(
        self,
        tracer: LangGraphTracer,
        workflow_ctx: TraceContext,
        *,
        graph_agent_ids: frozenset[str] | None = None,
    ) -> None:
        super().__init__()
        self._tracer = tracer
        self._workflow_ctx = workflow_ctx
        self._graph_agent_ids = graph_agent_ids
        self._run_to_agent: dict[str, AgentNode] = {}
        self._run_tokens: dict[str, Token[TraceContext | None]] = {}

    def on_chain_start(
        self,
        serialized: dict[str, Any],
        inputs: dict[str, Any],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        **kwargs: object,
    ) -> None:
        name = _resolve_chain_node_name(serialized, metadata)
        if not name:
            return
        if self._graph_agent_ids is not None and name not in self._graph_agent_ids:
            return
        base_ctx = _resolve_parent_ctx(self._workflow_ctx)
        ctx = base_ctx.child()
        agent = AgentNode(
            agent_id=name,
            agent_name=name,
            agent_role="agent",
            framework="langgraph",
        )
        key = str(run_id)
        self._run_to_agent[key] = agent
        self._run_tokens[key] = _ACTIVE_PARENT_CTX.set(ctx)
        self._tracer.on_agent_start(ctx, agent, span_key=key)

    def on_chain_end(
        self,
        outputs: dict[str, Any],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        key = str(run_id)
        agent = self._run_to_agent.pop(key, None)
        token = self._run_tokens.pop(key, None)
        if agent is None:
            if token is not None:
                _ACTIVE_PARENT_CTX.reset(token)
            return
        self._tracer.on_agent_end(self._workflow_ctx, agent, span_key=key)
        if token is not None:
            _ACTIVE_PARENT_CTX.reset(token)

    def on_chain_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        key = str(run_id)
        agent = self._run_to_agent.pop(key, None)
        token = self._run_tokens.pop(key, None)
        if agent is None:
            if token is not None:
                _ACTIVE_PARENT_CTX.reset(token)
            return
        self._tracer.on_agent_end(self._workflow_ctx, agent, span_key=key, error=error)
        if token is not None:
            _ACTIVE_PARENT_CTX.reset(token)


def build_langgraph_agent_callback_handler(
    tracer: LangGraphTracer,
    workflow_ctx: TraceContext,
    *,
    graph_agent_ids: frozenset[str] | None = None,
) -> PulseTraceLangGraphAgentCallbackHandler:
    """Factory for :class:`PulseTraceLangGraphAgentCallbackHandler`.

    Pass the handler in ``config["callbacks"]``.
    """
    return PulseTraceLangGraphAgentCallbackHandler(
        tracer,
        workflow_ctx,
        graph_agent_ids=graph_agent_ids,
    )


def traced_invoke(
    app: Any,  # noqa: ANN401
    payload: Mapping[str, Any],
    tracer: LangGraphTracer,
    *,
    workflow_key: str,
    workflow_display_name: str,
    workflow_role: str | None = "orchestrator",
    workflow_ctx: TraceContext | None = None,
    config: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], TraceContext]:
    """
    Wrap ``app.invoke`` with workflow-level ``llm_call`` spans and handoff spans from messages.

    Pass ``workflow_ctx`` when tool wrappers were built against the same context so trace/session
    IDs line up. If omitted, a new :class:`TraceContext` is created.

    Handoff spans use the assistant ``name`` / metadata on each
    :class:`~langchain_core.messages.AIMessage` when available, so edges reflect real
    agent-to-agent routing instead of the workflow key.

    Returns ``(result, workflow_ctx)`` so callers can log ``workflow_ctx.trace_id``.
    """
    workflow_ctx = workflow_ctx or TraceContext()
    agent = AgentNode(
        agent_id=workflow_key,
        agent_name=workflow_display_name,
        agent_role=workflow_role,
        framework="langgraph",
    )
    tracer.on_agent_start(workflow_ctx, agent)
    try:
        if config is not None:
            result: dict[str, Any] = app.invoke(dict(payload), config)  # type: ignore[assignment]
        else:
            result = app.invoke(dict(payload))  # type: ignore[assignment]
    finally:
        tracer.on_agent_end(workflow_ctx, agent)

    messages = result.get("messages") or []
    for source_id, _tool_name, target in _handoff_edges_from_messages(messages):
        tracer.on_message(
            workflow_ctx.child(),
            {
                "event": "handoff",
                "source_agent_id": source_id,
                "target_agent_id": target,
            },
        )
    return result, workflow_ctx


def ensure_openai_api_key() -> None:
    import os

    if not (os.getenv("OPENAI_API_KEY") or os.getenv("OPENROUTER_API_KEY")):
        raise RuntimeError(
            "Set OPENAI_API_KEY (OpenAI) or OPENROUTER_API_KEY (OpenRouter) before running "
            "agent_tests workflows."
        )
