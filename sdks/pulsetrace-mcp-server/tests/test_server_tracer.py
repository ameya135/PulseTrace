"""Tests for MCPServerTracer — server-side MCP span extraction.

TDD: write failing tests first, then implement to make them pass.
"""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest
from pulsetrace_core.models import Span
from pulsetrace_mcp_server.server_tracer import MCPServerTracer


class TestMCPServerTracerTraceparent:
    """traceparent header extraction → child span."""

    def _make_tracer(self, **kwargs: object) -> tuple[MCPServerTracer, MagicMock]:
        exporter = MagicMock()
        tracer = MCPServerTracer(exporter=exporter, server_name="test-server", **kwargs)
        return tracer, exporter

    def test_traceparent_extracted_child_span_created(self) -> None:
        """traceparent in inbound headers → child span has correct parent_span_id."""
        tracer, exporter = self._make_tracer()
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        traceparent = f"00-{parent_trace_id.hex}-{parent_span_id.hex[:16]}-01"

        with tracer.handle_request(
            headers={"traceparent": traceparent},
            tool_name="search",
            params={"query": "hello"},
        ) as span:
            assert isinstance(span, Span)
            assert span.trace_id == parent_trace_id
            # parent_span_id should be the incoming span_id from traceparent
            assert span.parent_span_id is not None
            # The child span_id must be a NEW uuid (not equal to parent_span_id)
            assert span.span_id != uuid.UUID(parent_span_id.hex[:16].ljust(32, "0"))

        exporter.export.assert_called_once()
        exported: Span = exporter.export.call_args[0][0]
        assert exported.framework == "mcp"
        assert exported.operation_type == "tool_call"
        assert exported.status == "ok"

    def test_tool_name_recorded_in_attributes(self) -> None:
        tracer, exporter = self._make_tracer()
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        traceparent = f"00-{parent_trace_id.hex}-{parent_span_id.hex[:16]}-01"

        with tracer.handle_request(
            headers={"traceparent": traceparent},
            tool_name="calculator",
            params={"expr": "1+1"},
        ):
            pass

        exported: Span = exporter.export.call_args[0][0]
        assert exported.otel_attributes.get("pt.mcp.tool_name") == "calculator"
        assert exported.otel_attributes.get("pt.mcp.server_name") == "test-server"

    def test_no_traceparent_creates_root_span(self) -> None:
        """When no traceparent is present, a new root span is created (parent_span_id is None)."""
        tracer, exporter = self._make_tracer()
        with tracer.handle_request(
            headers={},
            tool_name="ping",
            params={},
        ) as span:
            assert span.parent_span_id is None

        exporter.export.assert_called_once()

    def test_error_in_body_sets_span_status_error(self) -> None:
        tracer, exporter = self._make_tracer()
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        traceparent = f"00-{parent_trace_id.hex}-{parent_span_id.hex[:16]}-01"

        with pytest.raises(RuntimeError, match="tool failed"):
            with tracer.handle_request(
                headers={"traceparent": traceparent},
                tool_name="broken_tool",
                params={},
            ):
                raise RuntimeError("tool failed")

        exported: Span = exporter.export.call_args[0][0]
        assert exported.status == "error"
        assert "tool failed" in (exported.error_message or "")

    def test_span_has_duration_after_context_exit(self) -> None:
        tracer, exporter = self._make_tracer()
        with tracer.handle_request(headers={}, tool_name="t", params={}):
            pass

        exported: Span = exporter.export.call_args[0][0]
        assert exported.duration_ms is not None
        assert exported.duration_ms >= 0.0

    def test_case_insensitive_traceparent_header(self) -> None:
        """Headers should be read case-insensitively."""
        tracer, exporter = self._make_tracer()
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        traceparent = f"00-{parent_trace_id.hex}-{parent_span_id.hex[:16]}-01"

        with tracer.handle_request(
            headers={"TraceParent": traceparent},
            tool_name="t",
            params={},
        ) as span:
            assert span.trace_id == parent_trace_id

    def test_server_version_in_attributes(self) -> None:
        tracer, exporter = self._make_tracer(server_version="2.3.1")
        with tracer.handle_request(headers={}, tool_name="t", params={}):
            pass

        exported: Span = exporter.export.call_args[0][0]
        assert exported.otel_attributes.get("pt.mcp.server_version") == "2.3.1"

    def test_capture_payloads_false_redacts(self) -> None:
        tracer, exporter = self._make_tracer(capture_payloads=False)
        with tracer.handle_request(
            headers={},
            tool_name="t",
            params={"secret": "data"},
        ) as span:
            span.input_payload = {"secret": "data"}

        exported: Span = exporter.export.call_args[0][0]
        assert exported.input_payload is None

    def test_capture_payloads_true_retains(self) -> None:
        tracer, exporter = self._make_tracer(capture_payloads=True)
        with tracer.handle_request(
            headers={},
            tool_name="t",
            params={"msg": "hello"},
        ) as span:
            span.input_payload = {"msg": "hello"}

        exported: Span = exporter.export.call_args[0][0]
        assert exported.input_payload == {"msg": "hello"}
