"""Integration tests: context write/read/miss through tracer → span → export cycle."""

from __future__ import annotations

from unittest.mock import MagicMock

from pulsetrace_core.tracer import Tracer


def test_context_write_attached_to_span() -> None:
    """track_context_write inside a span → exported span has 1 context_write event."""
    exporter = MagicMock()
    tracer = Tracer(exporter=exporter)

    with tracer.start_span(
        agent_id="agent-writer",
        agent_name="Writer Agent",
        framework="custom",
        operation_type="state_update",
    ) as span:
        tracer.track_context_write("session_data", {"user": "alice"}, "agent-writer", span.span_id)

    exported = exporter.export.call_args[0][0]
    assert len(exported.context_events) == 1
    ev = exported.context_events[0]
    assert ev.event_type == "context_write"
    assert ev.context_key == "session_data"
    assert ev.agent_id == "agent-writer"
    assert ev.found is True
    assert ev.value_hash is not None


def test_context_read_attached_to_span() -> None:
    """track_context_read(found=True) → exported span has 1 context_read event."""
    exporter = MagicMock()
    tracer = Tracer(exporter=exporter)

    with tracer.start_span(
        agent_id="agent-reader",
        agent_name="Reader Agent",
        framework="langgraph",
        operation_type="llm_call",
    ) as span:
        tracer.track_context_read("session_data", "agent-reader", True, span.span_id)

    exported = exporter.export.call_args[0][0]
    assert len(exported.context_events) == 1
    ev = exported.context_events[0]
    assert ev.event_type == "context_read"
    assert ev.context_key == "session_data"
    assert ev.agent_id == "agent-reader"
    assert ev.found is True


def test_context_miss_attached_to_span() -> None:
    """track_context_read(found=False) → exported span has 1 context_miss event."""
    exporter = MagicMock()
    tracer = Tracer(exporter=exporter)

    with tracer.start_span(
        agent_id="agent-reader",
        agent_name="Reader Agent",
        framework="autogen",
        operation_type="decision",
    ) as span:
        tracer.track_context_read("missing_key", "agent-reader", False, span.span_id)

    exported = exporter.export.call_args[0][0]
    assert len(exported.context_events) == 1
    ev = exported.context_events[0]
    assert ev.event_type == "context_miss"
    assert ev.context_key == "missing_key"
    assert ev.agent_id == "agent-reader"
    assert ev.found is False


def test_multiple_context_events_across_agents() -> None:
    """Write from A, read from B, miss from C each produce correctly-typed events on their spans."""
    exporter = MagicMock()
    tracer = Tracer(exporter=exporter)

    # Span A: agent writes shared state
    with tracer.start_span(
        agent_id="agent-A",
        agent_name="Agent A",
        framework="custom",
        operation_type="state_update",
    ) as span_a:
        tracer.track_context_write("shared_key", {"payload": 42}, "agent-A", span_a.span_id)

    # Span B: agent reads shared state (found)
    with tracer.start_span(
        agent_id="agent-B",
        agent_name="Agent B",
        framework="custom",
        operation_type="llm_call",
    ) as span_b:
        tracer.track_context_read("shared_key", "agent-B", True, span_b.span_id)

    # Span C: agent reads shared state (miss)
    with tracer.start_span(
        agent_id="agent-C",
        agent_name="Agent C",
        framework="custom",
        operation_type="llm_call",
    ) as span_c:
        tracer.track_context_read("shared_key", "agent-C", False, span_c.span_id)

    # exporter.export was called 3 times; collect in order
    calls = exporter.export.call_args_list
    assert len(calls) == 3

    exported_a = calls[0][0][0]
    exported_b = calls[1][0][0]
    exported_c = calls[2][0][0]

    # Span A: context_write
    assert len(exported_a.context_events) == 1
    assert exported_a.context_events[0].event_type == "context_write"
    assert exported_a.context_events[0].agent_id == "agent-A"

    # Span B: context_read
    assert len(exported_b.context_events) == 1
    assert exported_b.context_events[0].event_type == "context_read"
    assert exported_b.context_events[0].agent_id == "agent-B"
    assert exported_b.context_events[0].found is True

    # Span C: context_miss
    assert len(exported_c.context_events) == 1
    assert exported_c.context_events[0].event_type == "context_miss"
    assert exported_c.context_events[0].agent_id == "agent-C"
    assert exported_c.context_events[0].found is False
