"""Tests for A2ATracer — cross-framework x-trace-context header extraction."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest
from pulsetrace_mcp_server.a2a import A2AContext, A2ATracer


class TestA2ATracer:
    def _make_tracer(self, **kwargs: object) -> tuple[A2ATracer, MagicMock]:
        exporter = MagicMock()
        tracer = A2ATracer(exporter=exporter, server_name="a2a-server", **kwargs)
        return tracer, exporter

    def _make_a2a_header(
        self,
        trace_id: uuid.UUID | None = None,
        span_id: uuid.UUID | None = None,
        from_framework: str = "langgraph",
    ) -> str:
        """Build an x-trace-context header value."""
        t = trace_id or uuid.uuid4()
        s = span_id or uuid.uuid4()
        return f"00-{t.hex}-{s.hex[:16]}-01;fw={from_framework}"

    def test_x_trace_context_extracted_as_cross_framework(self) -> None:
        """x-trace-context header → span has cross_framework=True attribute."""
        tracer, exporter = self._make_tracer()
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        header = self._make_a2a_header(parent_trace_id, parent_span_id, "langgraph")

        with tracer.handle_delegation(
            headers={"x-trace-context": header},
            tool_name="delegate_task",
            params={"task": "summarize"},
            from_framework="langgraph",
            to_framework="autogen",
        ) as span:
            assert span.trace_id == parent_trace_id
            assert span.parent_span_id is not None

        exported = exporter.export.call_args[0][0]
        assert exported.otel_attributes.get("pt.a2a.cross_framework") is True
        assert exported.otel_attributes.get("pt.a2a.from_framework") == "langgraph"
        assert exported.otel_attributes.get("pt.a2a.to_framework") == "autogen"

    def test_a2a_context_parses_header(self) -> None:
        """A2AContext.from_header parses the traceparent portion correctly."""
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        header = f"00-{parent_trace_id.hex}-{parent_span_id.hex[:16]}-01;fw=crewai"

        ctx = A2AContext.from_header(header)
        assert ctx.trace_id == parent_trace_id
        assert ctx.from_framework == "crewai"

    def test_a2a_context_without_framework_extension(self) -> None:
        """A2AContext.from_header works on plain W3C traceparent (no ;fw= extension)."""
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        header = f"00-{parent_trace_id.hex}-{parent_span_id.hex[:16]}-01"

        ctx = A2AContext.from_header(header)
        assert ctx.trace_id == parent_trace_id
        assert ctx.from_framework is None

    def test_a2a_context_multi_semicolon_extensions(self) -> None:
        """A2AContext.from_header parses fw= with multiple semicolon-separated extensions."""
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        session_id = uuid.uuid4()
        # Header with extra extensions after fw=
        span_hex = parent_span_id.hex[:16]
        header = (
            f"00-{parent_trace_id.hex}-{span_hex}-01;" f"fw=langgraph;sid={session_id};another=val"
        )

        ctx = A2AContext.from_header(header)
        assert ctx.trace_id == parent_trace_id
        assert ctx.from_framework == "langgraph"
        assert ctx.session_id == session_id

    def test_x_session_id_header_is_preserved(self) -> None:
        tracer, _ = self._make_tracer()
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        session_id = uuid.uuid4()
        header = self._make_a2a_header(parent_trace_id, parent_span_id, "langgraph")

        ctx = tracer._extract_context({"x-trace-context": header, "x-session-id": str(session_id)})

        assert ctx.trace_id == parent_trace_id
        assert ctx.session_id == session_id

    def test_invalid_header_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Invalid"):
            A2AContext.from_header("bad-header")

    def test_no_a2a_header_falls_back_to_traceparent(self) -> None:
        """If x-trace-context absent but traceparent present, treat as non-cross-framework."""
        tracer, exporter = self._make_tracer()
        parent_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        traceparent = f"00-{parent_trace_id.hex}-{parent_span_id.hex[:16]}-01"

        with tracer.handle_delegation(
            headers={"traceparent": traceparent},
            tool_name="task",
            params={},
            from_framework="langgraph",
            to_framework="autogen",
        ) as span:
            assert span.trace_id == parent_trace_id

        exported = exporter.export.call_args[0][0]
        # Should still mark as cross-framework since from/to frameworks differ
        assert exported.otel_attributes.get("pt.a2a.cross_framework") is True

    def test_no_headers_creates_root_span(self) -> None:
        """No context headers → new root span."""
        tracer, exporter = self._make_tracer()
        with tracer.handle_delegation(
            headers={},
            tool_name="task",
            params={},
            from_framework="langgraph",
            to_framework="langgraph",
        ) as span:
            assert span.parent_span_id is None

    def test_cross_framework_trace_unified_graph(self) -> None:
        """Spans from A2A delegation share same trace_id as parent."""
        tracer, exporter = self._make_tracer()
        shared_trace_id = uuid.uuid4()
        parent_span_id = uuid.uuid4()
        header = self._make_a2a_header(shared_trace_id, parent_span_id, "langgraph")

        with tracer.handle_delegation(
            headers={"x-trace-context": header},
            tool_name="delegate",
            params={},
            from_framework="langgraph",
            to_framework="crewai",
        ) as span:
            # Same trace_id means unified graph
            assert span.trace_id == shared_trace_id

    def test_span_status_error_on_exception(self) -> None:
        tracer, exporter = self._make_tracer()
        with pytest.raises(ValueError):
            with tracer.handle_delegation(
                headers={},
                tool_name="task",
                params={},
                from_framework="autogen",
                to_framework="crewai",
            ):
                raise ValueError("delegation failed")

        exported = exporter.export.call_args[0][0]
        assert exported.status == "error"
