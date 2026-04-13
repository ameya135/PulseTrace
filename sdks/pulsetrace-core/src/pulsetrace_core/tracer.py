from __future__ import annotations

import hashlib
import json
import os
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Literal, cast

from .context import TraceContext
from .exporter import SpanExporter
from .models import ContextEvent, Span

_Framework = Literal["langgraph", "autogen", "crewai", "mcp", "openai-agents", "custom"]
_OperationType = Literal[
    "llm_call",
    "tool_call",
    "subagent_invocation",
    "handoff",
    "message_send",
    "message_receive",
    "state_update",
    "decision",
]


class Tracer:
    def __init__(
        self,
        exporter: SpanExporter,
        capture_payloads: bool | None = None,
        session_id: uuid.UUID | None = None,
    ) -> None:
        self._exporter = exporter
        self._capture_payloads = capture_payloads
        if self._capture_payloads is None:
            self._capture_payloads = (
                os.getenv("PULSETRACE_CAPTURE_PAYLOADS", "false").lower() == "true"
            )
        self._redact = os.getenv("PULSETRACE_REDACT_PAYLOADS", "false").lower() == "true"
        self._session_id = session_id or uuid.uuid4()
        self._pending_context_events: dict[uuid.UUID, list[ContextEvent]] = {}

    @contextmanager
    def start_span(
        self,
        agent_id: str,
        agent_name: str,
        framework: str,
        operation_type: str,
        parent_ctx: TraceContext | None = None,
        trace_id: uuid.UUID | None = None,
        *,
        context: TraceContext | None = None,
    ) -> Generator[Span, None, None]:
        """Start a span.

        If ``context`` is set, it is used as-is (no child()); use for MCP/outbound alignment.
        """
        if context is not None:
            ctx = context
        elif parent_ctx is not None:
            ctx = parent_ctx.child()
        else:
            ctx = TraceContext(session_id=self._session_id)
        if trace_id:
            ctx.trace_id = trace_id

        span = Span(
            span_id=ctx.span_id,
            trace_id=ctx.trace_id,
            parent_span_id=ctx.parent_span_id,
            session_id=ctx.session_id,
            agent_id=agent_id,
            agent_name=agent_name,
            framework=cast(_Framework, framework),
            operation_type=cast(_OperationType, operation_type),
            start_time=datetime.now(tz=UTC),
        )
        try:
            yield span
            span.end_time = datetime.now(tz=UTC)
            span.duration_ms = (span.end_time - span.start_time).total_seconds() * 1000
        except Exception as e:
            span.status = "error"
            span.error_message = str(e)
            span.end_time = datetime.now(tz=UTC)
            raise
        finally:
            if not self._capture_payloads:
                span.input_payload = None
                span.output_payload = None
            elif self._redact:
                for field_name in ("input_payload", "output_payload"):
                    payload = getattr(span, field_name)
                    if payload is not None:
                        size = len(str(payload).encode())
                        setattr(span, field_name, {"redacted": True, "size_bytes": size})
            pending = self._pending_context_events.pop(span.span_id, [])
            if pending:
                span.context_events = list(span.context_events) + pending
            self._exporter.export(span)

    def track_context_write(
        self,
        context_key: str,
        value: Any,
        agent_id: str,
        span_id: uuid.UUID,
    ) -> None:
        """Record a shared-state write; events are attached to the span on export."""
        value_str = json.dumps(value, default=str, sort_keys=True)
        value_hash = hashlib.sha256(value_str.encode()).hexdigest()
        value_size = len(value_str.encode())
        preview = value_str[:100] + "..." if len(value_str) > 100 else value_str
        ev = ContextEvent(
            event_id=uuid.uuid4(),
            span_id=span_id,
            event_type="context_write",
            context_key=context_key,
            agent_id=agent_id,
            timestamp=datetime.now(tz=UTC),
            value_hash=value_hash,
            value_preview=preview,
            value_size_bytes=value_size,
            found=True,
        )
        self._pending_context_events.setdefault(span_id, []).append(ev)

    def track_context_read(
        self,
        context_key: str,
        agent_id: str,
        found: bool,
        span_id: uuid.UUID,
    ) -> None:
        """Record a shared-state read or miss; events are attached to the span on export."""
        ev = ContextEvent(
            event_id=uuid.uuid4(),
            span_id=span_id,
            event_type="context_read" if found else "context_miss",
            context_key=context_key,
            agent_id=agent_id,
            timestamp=datetime.now(tz=UTC),
            found=found,
        )
        self._pending_context_events.setdefault(span_id, []).append(ev)

    @contextmanager
    def start_mcp_span(
        self,
        agent_id: str,
        agent_name: str,
        tool_name: str,
        outbound_headers: dict[str, Any],
        server_manifest: dict[str, Any] | None = None,
    ) -> Generator[Span, None, None]:
        """
        MCP tool invocation span. Injects W3C traceparent into outbound_headers.
        Optionally records manifest validation when server_manifest is provided (Tier 1 eval).
        """
        ctx = TraceContext(session_id=self._session_id)
        outbound_headers["traceparent"] = ctx.traceparent()
        with self.start_span(
            agent_id=agent_id,
            agent_name=agent_name,
            framework="mcp",
            operation_type="tool_call",
            context=ctx,
        ) as span:
            span.otel_attributes["pt.mcp.tool_name"] = tool_name
            if server_manifest is not None:
                span.otel_attributes["pt.mcp.manifest_validated"] = True
            yield span
