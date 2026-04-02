from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Literal, cast

from .context import TraceContext
from .exporter import SpanExporter
from .models import Span

_Framework = Literal["langgraph", "autogen", "crewai", "mcp", "custom"]
_OperationType = Literal[
    "llm_call",
    "tool_call",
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

    @contextmanager
    def start_span(
        self,
        agent_id: str,
        agent_name: str,
        framework: str,
        operation_type: str,
        parent_ctx: TraceContext | None = None,
        trace_id: uuid.UUID | None = None,
    ) -> Generator[Span, None, None]:
        ctx = parent_ctx.child() if parent_ctx else TraceContext(session_id=self._session_id)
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
            self._exporter.export(span)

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
        ) as span:
            span.otel_attributes["pt.mcp.tool_name"] = tool_name
            if server_manifest is not None:
                span.otel_attributes["pt.mcp.manifest_validated"] = True
            yield span
