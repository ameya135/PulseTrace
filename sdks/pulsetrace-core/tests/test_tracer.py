from unittest.mock import MagicMock

import pytest
from pulsetrace_core.models import Span
from pulsetrace_core.tracer import Tracer


class TestTracer:
    def test_context_manager_creates_span(self) -> None:
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter)
        with tracer.start_span(
            agent_id="agent-1",
            agent_name="Planner",
            framework="langgraph",
            operation_type="llm_call",
        ) as span:
            assert isinstance(span, Span)
            span.input_tokens = 100
            span.output_tokens = 50

        mock_exporter.export.assert_called_once()
        exported = mock_exporter.export.call_args[0][0]
        assert exported.input_tokens == 100

    def test_payload_capture_requires_env_flag(self) -> None:
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter, capture_payloads=False)
        with tracer.start_span(
            agent_id="a", agent_name="A", framework="custom", operation_type="tool_call"
        ) as span:
            span.input_payload = {"prompt": "secret data"}

        exported = mock_exporter.export.call_args[0][0]
        assert exported.input_payload is None  # not captured

    def test_payload_capture_when_enabled(self) -> None:
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter, capture_payloads=True)
        with tracer.start_span(
            agent_id="a", agent_name="A", framework="custom", operation_type="tool_call"
        ) as span:
            span.input_payload = {"prompt": "data"}

        exported = mock_exporter.export.call_args[0][0]
        assert exported.input_payload == {"prompt": "data"}

    def test_error_span_captures_exception(self) -> None:
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter)
        with pytest.raises(ValueError):
            with tracer.start_span(
                agent_id="a", agent_name="A", framework="autogen", operation_type="llm_call"
            ) as _span:
                raise ValueError("LLM timeout")

        exported = mock_exporter.export.call_args[0][0]
        assert exported.status == "error"
        assert "LLM timeout" in exported.error_message

    def test_mcp_span_injects_traceparent(self) -> None:
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter)
        headers = {}
        with tracer.start_mcp_span(
            agent_id="agent-1",
            agent_name="Planner",
            tool_name="search_tool",
            outbound_headers=headers,
        ) as span:
            span.input_tokens = 50

        assert "traceparent" in headers
        assert headers["traceparent"].startswith("00-")
        mock_exporter.export.assert_called_once()
        exported = mock_exporter.export.call_args[0][0]
        assert exported.operation_type == "tool_call"
        assert exported.otel_attributes.get("pt.mcp.tool_name") == "search_tool"

    def test_mcp_span_with_server_manifest(self) -> None:
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter)
        headers = {}
        manifest = {"tools": [{"name": "search_tool"}]}
        with tracer.start_mcp_span(
            agent_id="agent-1",
            agent_name="Planner",
            tool_name="search_tool",
            outbound_headers=headers,
            server_manifest=manifest,
        ) as span:
            span.input_tokens = 10

        exported = mock_exporter.export.call_args[0][0]
        assert exported.otel_attributes.get("pt.mcp.manifest_validated") is True
