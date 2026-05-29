"""MCPServerTracer — server-side MCP instrumentation.

Extracts W3C ``traceparent`` (or A2A ``x-trace-context``) from inbound request
headers and creates a child span, enabling end-to-end distributed tracing
across the MCP client → server boundary.

Optionally validates tool parameters against a JSON Schema manifest (Tier 1
eval) and records the result in ``otel_attributes``.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, cast

from pulsetrace_core.context import TraceContext
from pulsetrace_core.exporter import SpanExporter
from pulsetrace_core.models import Span
from pulsetrace_core.tracer import _Framework, _OperationType

from .capability import CapabilityValidator


class MCPServerTracer:
    """Server-side MCP tracer.

    Handles inbound MCP requests by:

    1. Extracting ``traceparent`` or ``x-trace-context`` from request headers.
    2. Creating a child :class:`~pulsetrace_core.models.Span` linked to the
       upstream caller's trace.
    3. Optionally validating ``params`` against a JSON Schema ``manifest``
       (Tier 1 deterministic evaluation).
    4. Exporting the completed span via the configured :class:`SpanExporter`.

    Usage::

        from pulsetrace_mcp_server import MCPServerTracer
        from pulsetrace_core.exporter import BatchExporter, OTLPHTTPExporter

        tracer = MCPServerTracer(
            exporter=BatchExporter(OTLPHTTPExporter()),
            server_name="my-mcp-server",
        )

        # Inside your MCP request handler:
        with tracer.handle_request(
            headers=request.headers,
            tool_name=tool_name,
            params=tool_params,
            manifest=TOOL_SCHEMAS.get(tool_name),
        ) as span:
            result = execute_tool(tool_name, tool_params)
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
    def handle_request(
        self,
        headers: dict[str, Any],
        tool_name: str,
        params: dict[str, Any],
        manifest: dict[str, Any] | None = None,
    ) -> Generator[Span, None, None]:
        """Context manager for tracing an inbound MCP tool request.

        Extracts the parent trace context from ``headers`` (case-insensitive),
        creates a child span, and exports it when the context block exits.

        If *manifest* is provided, the *params* are validated against it using
        :class:`~pulsetrace_mcp_server.capability.CapabilityValidator` and the
        result is stored in ``span.otel_attributes`` under:

        - ``pt.mcp.schema_valid`` — ``True``/``False``
        - ``pt.mcp.schema_errors`` — list of error strings (empty if valid)

        Yields:
            The in-progress :class:`~pulsetrace_core.models.Span`.  Callers can
            set additional fields (e.g., ``output_payload``, ``output_tokens``).

        Raises:
            Re-raises any exception from the body, after recording
            ``span.status = "error"`` and ``span.error_message``.
        """
        ctx = self._extract_context(headers)

        otel_attributes: dict[str, Any] = {
            "pt.mcp.tool_name": tool_name,
            "pt.mcp.server_name": self._server_name,
            "pt.mcp.server_version": self._server_version,
        }

        # Surface from_framework when x-trace-context is present and parseable
        normalized_headers = {k.lower(): v for k, v in headers.items()}
        a2a_header = normalized_headers.get("x-trace-context")
        if a2a_header:
            try:
                from .a2a import A2AContext

                a2a_ctx = A2AContext.from_header(a2a_header)
                if a2a_ctx.from_framework is not None:
                    otel_attributes["pt.mcp.from_framework"] = a2a_ctx.from_framework
            except ValueError:
                pass

        # Tier 1 eval: JSON Schema validation
        if manifest is not None:
            validator = CapabilityValidator(manifest=manifest)
            result = validator.validate(params)
            otel_attributes["pt.mcp.schema_valid"] = result.valid
            otel_attributes["pt.mcp.schema_errors"] = result.errors

        span = Span(
            span_id=ctx.span_id,
            trace_id=ctx.trace_id,
            parent_span_id=ctx.parent_span_id,
            session_id=ctx.session_id,
            agent_id=self._server_name,
            agent_name=self._server_name,
            framework=cast(_Framework, "mcp"),
            operation_type=cast(_OperationType, "tool_call"),
            start_time=datetime.now(tz=UTC),
            otel_attributes=otel_attributes,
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
        """Extract trace context from headers (case-insensitive).

        Priority:
        1. ``x-trace-context`` (A2A protocol header)
        2. ``traceparent`` (W3C standard)
        3. New root span if neither is present.
        """
        normalized = {k.lower(): v for k, v in headers.items()}
        explicit_session_id: uuid.UUID | None = None
        raw_session_id = normalized.get("x-session-id")
        if raw_session_id:
            try:
                explicit_session_id = uuid.UUID(str(raw_session_id))
            except ValueError:
                explicit_session_id = None

        # Try A2A x-trace-context first
        a2a_header = normalized.get("x-trace-context")
        if a2a_header:
            try:
                # Import here to avoid circular; a2a module imports from here via tests only
                from .a2a import A2AContext

                a2a_ctx = A2AContext.from_header(a2a_header)
                return TraceContext(
                    trace_id=a2a_ctx.trace_id,
                    span_id=uuid.uuid4(),
                    session_id=explicit_session_id or a2a_ctx.session_id or uuid.uuid4(),
                    parent_span_id=a2a_ctx.parent_span_id,
                )
            except ValueError:
                pass

        # Fall back to W3C traceparent
        traceparent = normalized.get("traceparent")
        if traceparent:
            try:
                return TraceContext.from_traceparent(traceparent)
            except ValueError:
                pass

        # No context — start a new root trace
        return TraceContext()
