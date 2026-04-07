"""Context events attached to exported spans."""

from __future__ import annotations

from unittest.mock import MagicMock

from pulsetrace_core.tracer import Tracer


def test_context_events_attached_to_span_on_export() -> None:
    exporter = MagicMock()
    tracer = Tracer(exporter=exporter)
    with tracer.start_span(
        agent_id="a",
        agent_name="A",
        framework="langgraph",
        operation_type="llm_call",
    ) as span:
        tracer.track_context_write("key", "value", "a", span.span_id)
    exported = exporter.export.call_args[0][0]
    assert len(exported.context_events) >= 1
    assert exported.context_events[0].event_type == "context_write"
    assert exported.context_events[0].context_key == "key"
