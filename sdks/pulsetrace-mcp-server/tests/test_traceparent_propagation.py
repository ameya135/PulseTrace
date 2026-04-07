"""W3C traceparent and A2A header propagation compliance for MCP server tracer."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

from pulsetrace_core.context import TraceContext
from pulsetrace_mcp_server import MCPServerTracer


def _traceparent_parts(trace_id: str, parent_id: str) -> tuple[str, str, str]:
    """Build W3C traceparent version 00."""
    tid = trace_id.replace("-", "")[:32].ljust(32, "0")
    pid = parent_id.replace("-", "")[:16].ljust(16, "0")
    return tid, pid, f"00-{tid}-{pid}-01"


def test_traceparent_inherits_trace_id_new_span_id() -> None:
    tid_hex = "a" * 32
    pid_hex = "b" * 16
    tp = f"00-{tid_hex}-{pid_hex}-01"
    ctx = TraceContext.from_traceparent(tp)
    assert str(ctx.trace_id).replace("-", "")[:32] == tid_hex[:32]
    assert str(ctx.parent_span_id).replace("-", "")[:16] == pid_hex[:16]


def test_mcp_tracer_preserves_trace_from_traceparent() -> None:
    exporter = MagicMock()
    tracer = MCPServerTracer(exporter=exporter, server_name="srv", server_version="1.0.0")
    tid, pid, tp = _traceparent_parts("f" * 32, "e" * 16)
    headers = {"traceparent": tp, "Host": "localhost"}
    with tracer.handle_request(headers=headers, tool_name="t1", params={}) as span:
        assert str(span.trace_id).replace("-", "").startswith(tid[:32])
        assert span.parent_span_id is not None


def test_mcp_tracer_case_insensitive_traceparent() -> None:
    exporter = MagicMock()
    tracer = MCPServerTracer(exporter=exporter, server_name="srv", server_version="1.0.0")
    tid, pid, tp = _traceparent_parts("c" * 32, "d" * 16)
    headers = {"TraceParent": tp}
    with tracer.handle_request(headers=headers, tool_name="t1", params={}) as span:
        assert str(span.trace_id).replace("-", "").startswith(tid[:32])


def test_a2a_x_trace_context_priority_over_traceparent() -> None:
    exporter = MagicMock()
    tracer = MCPServerTracer(exporter=exporter, server_name="srv", server_version="1.0.0")
    # A2A format: 00-<trace 32 hex>-<parent 16 hex>-01
    a2a_tid = "1" * 32
    a2a_pid = "2" * 16
    xtc = f"00-{a2a_tid}-{a2a_pid}-01"
    wrong_tp = f"00-{'3' * 32}-{'4' * 16}-01"
    headers = {"x-trace-context": xtc, "traceparent": wrong_tp}
    with tracer.handle_request(headers=headers, tool_name="t1", params={}) as span:
        assert str(span.trace_id).replace("-", "").startswith(a2a_tid[:32])


def test_invalid_traceparent_falls_back_to_new_trace() -> None:
    exporter = MagicMock()
    tracer = MCPServerTracer(exporter=exporter, server_name="srv", server_version="1.0.0")
    headers = {"traceparent": "not-a-valid-traceparent"}
    with tracer.handle_request(headers=headers, tool_name="t1", params={}) as span:
        # New root — trace_id should be a valid UUID string
        uuid.UUID(str(span.trace_id))
