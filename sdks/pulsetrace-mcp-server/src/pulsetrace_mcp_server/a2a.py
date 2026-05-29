"""A2ATracer — Agent-to-Agent delegation tracing via x-trace-context header.

The A2A protocol uses an ``x-trace-context`` header that extends the W3C
traceparent format with an optional ``;fw=<framework>`` suffix to identify
the originating framework (e.g., ``langgraph``, ``autogen``, ``crewai``).

Header format::

    x-trace-context: 00-<trace-id>-<span-id>-01[;fw=<framework>]

When this header is present, spans are annotated with cross-framework metadata
so the Agent Graph dashboard can render cross-framework edges distinctly.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

from pulsetrace_core.context import TraceContext
from pulsetrace_core.exporter import SpanExporter
from pulsetrace_core.models import Span
from pulsetrace_core.tracer import _Framework, _OperationType


@dataclass
class A2AContext:
    """Parsed A2A delegation context extracted from ``x-trace-context`` header."""

    trace_id: uuid.UUID
    parent_span_id: uuid.UUID
    from_framework: str | None = None
    session_id: uuid.UUID | None = None

    @classmethod
    def from_header(cls, header: str) -> A2AContext:
        """Parse ``x-trace-context`` header value.

        Supports both plain W3C traceparent and the extended ``[...];fw=<framework>`` form.

        Raises:
            ValueError: if the traceparent portion is malformed.
        """
        # Split off optional ;fw= extension — handle multiple semicolon-separated extensions
        from_framework: str | None = None
        session_id: uuid.UUID | None = None
        traceparent_part = header
        if ";" in header:
            traceparent_part, extensions_str = header.split(";", 1)
            for ext in extensions_str.split(";"):
                ext = ext.strip()
                if ext.startswith("fw="):
                    from_framework = ext[3:].strip() or None
                elif ext.startswith("sid="):
                    raw_session = ext[4:].strip()
                    if raw_session:
                        session_id = uuid.UUID(raw_session)

        parts = traceparent_part.strip().split("-")
        if len(parts) != 4 or parts[0] != "00":
            raise ValueError(f"Invalid x-trace-context traceparent portion: {header!r}")

        try:
            trace_id = uuid.UUID(parts[1])
            # W3C spec uses 16-char hex for span_id; pad to 32 for UUID
            parent_span_id = uuid.UUID(parts[2].ljust(32, "0"))
        except ValueError as exc:
            raise ValueError(f"Invalid x-trace-context traceparent portion: {header!r}") from exc

        return cls(
            trace_id=trace_id,
            parent_span_id=parent_span_id,
            from_framework=from_framework,
            session_id=session_id,
        )


class A2ATracer:
    """Traces cross-framework agent delegation via the A2A ``x-trace-context`` header.

    When an agent in one framework (e.g., LangGraph) delegates a task to an
    agent in another framework (e.g., AutoGen) via the A2A protocol, this
    tracer:

    1. Extracts the parent trace context from ``x-trace-context`` (or falls
       back to ``traceparent`` if the A2A header is absent).
    2. Creates a child span preserving the distributed trace.
    3. Annotates the span with cross-framework metadata used by the dashboard
       to render dashed cross-framework edges.

    Usage::

        from pulsetrace_core.exporter import BatchExporter, OTLPHTTPExporter

        tracer = A2ATracer(
            exporter=BatchExporter(OTLPHTTPExporter()), server_name="autogen-agent"
        )
        with tracer.handle_delegation(
            headers=request.headers,
            tool_name="summarize",
            params=payload,
            from_framework="langgraph",
            to_framework="autogen",
        ) as span:
            result = do_work()
            span.output_payload = result
    """

    def __init__(
        self,
        exporter: SpanExporter,
        server_name: str,
        server_version: str = "1.0.0",
        capture_payloads: bool | None = None,
    ) -> None:
        self._exporter = exporter
        self._server_name = server_name
        self._server_version = server_version
        self._capture_payloads = capture_payloads
        if self._capture_payloads is None:
            self._capture_payloads = (
                os.getenv("PULSETRACE_CAPTURE_PAYLOADS", "false").lower() == "true"
            )

    @contextmanager
    def handle_delegation(
        self,
        headers: dict[str, Any],
        tool_name: str,
        params: dict[str, Any],
        from_framework: str,
        to_framework: str,
    ) -> Generator[Span, None, None]:
        """Context manager that traces an A2A cross-framework delegation.

        Extracts trace context from ``x-trace-context`` header (preferred) or
        ``traceparent`` (fallback).  Annotates the resulting span with
        cross-framework metadata.

        Yields the in-progress :class:`~pulsetrace_core.models.Span` so callers
        can attach additional attributes (e.g., ``output_payload``).
        """
        ctx = self._extract_context(headers)
        is_cross_framework = from_framework != to_framework

        span = Span(
            span_id=ctx.span_id,
            trace_id=ctx.trace_id,
            parent_span_id=ctx.parent_span_id,
            session_id=ctx.session_id,
            agent_id=self._server_name,
            agent_name=self._server_name,
            framework=cast(_Framework, "mcp"),
            operation_type=cast(_OperationType, "handoff"),
            start_time=datetime.now(tz=UTC),
            otel_attributes={
                "pt.a2a.tool_name": tool_name,
                "pt.a2a.server_name": self._server_name,
                "pt.a2a.server_version": self._server_version,
                "pt.a2a.from_framework": from_framework,
                "pt.a2a.to_framework": to_framework,
                "pt.a2a.cross_framework": is_cross_framework,
            },
        )

        try:
            yield span
            span.end_time = datetime.now(tz=UTC)
            span.duration_ms = (span.end_time - span.start_time).total_seconds() * 1000
        except Exception as exc:
            span.status = "error"
            span.error_message = str(exc)
            span.end_time = datetime.now(tz=UTC)
            span.duration_ms = (span.end_time - span.start_time).total_seconds() * 1000
            raise
        finally:
            if not self._capture_payloads:
                span.input_payload = None
                span.output_payload = None
            self._exporter.export(span)

    def _extract_context(self, headers: dict[str, Any]) -> TraceContext:
        """Extract trace context from headers, trying x-trace-context then traceparent."""
        normalized = {k.lower(): v for k, v in headers.items()}
        explicit_session_id: uuid.UUID | None = None
        raw_session_id = normalized.get("x-session-id")
        if raw_session_id:
            try:
                explicit_session_id = uuid.UUID(str(raw_session_id))
            except ValueError:
                explicit_session_id = None

        # Prefer x-trace-context (A2A-native) over plain traceparent
        a2a_header = normalized.get("x-trace-context")
        if a2a_header:
            try:
                a2a_ctx = A2AContext.from_header(a2a_header)
                return TraceContext(
                    trace_id=a2a_ctx.trace_id,
                    span_id=uuid.uuid4(),
                    session_id=explicit_session_id or a2a_ctx.session_id or uuid.uuid4(),
                    parent_span_id=a2a_ctx.parent_span_id,
                )
            except ValueError:
                pass  # fall through to traceparent

        traceparent = normalized.get("traceparent")
        if traceparent:
            try:
                return TraceContext.from_traceparent(traceparent)
            except ValueError:
                pass

        # No context headers — create root span
        return TraceContext()
