from datetime import UTC, datetime
from typing import Any
from unittest.mock import Mock
from uuid import uuid4

from pulsetrace_core.context_tracker import ContextTracker
from pulsetrace_core.exporter import SpanExporter
from pulsetrace_core.models import ContextEvent, Span


def test_context_event_model_validation() -> None:
    event = ContextEvent(
        event_id=uuid4(),
        span_id=uuid4(),
        event_type="context_write",
        context_key="user_profile",
        agent_id="agent_1",
        timestamp=datetime.now(UTC),
        value_hash="abc123",
        value_preview="user: john...",
        value_size_bytes=1024,
        found=True,
    )
    assert event.context_key == "user_profile"
    assert event.agent_id == "agent_1"
    assert event.value_size_bytes == 1024


def test_context_event_miss_type() -> None:
    event = ContextEvent(
        event_id=uuid4(),
        span_id=uuid4(),
        event_type="context_miss",
        context_key="nonexistent_key",
        agent_id="agent_1",
        timestamp=datetime.now(UTC),
        found=False,
    )
    assert event.event_type == "context_miss"
    assert event.found is False


def test_span_with_context_events() -> None:
    span = Span(
        span_id=uuid4(),
        trace_id=uuid4(),
        session_id=uuid4(),
        agent_id="agent_1",
        agent_name="Test Agent",
        framework="custom",
        operation_type="llm_call",
        start_time=datetime.now(UTC),
        context_events=[
            ContextEvent(
                event_id=uuid4(),
                span_id=uuid4(),
                event_type="context_write",
                context_key="test_key",
                agent_id="agent_1",
                timestamp=datetime.now(UTC),
            )
        ],
    )
    assert len(span.context_events) == 1
    assert span.context_events[0].context_key == "test_key"


def test_context_tracker_initialization() -> None:
    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter)
    assert tracker._exporter == mock_exporter
    assert tracker._context_events == []
    assert tracker._context_snapshot == {}


def test_automatic_redaction_email() -> None:
    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter)

    test_value = {"email": "john@example.com", "name": "John"}
    redacted = tracker._redact_value(test_value)[0]

    assert "john@example.com" not in str(redacted)
    assert "***@***" in str(redacted) or "REDACTED" in str(redacted)


def test_automatic_redaction_api_key() -> None:
    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter)

    test_value = {"api_key": "sk-1234567890abcdef"}
    redacted = tracker._redact_value(test_value)[0]

    assert "sk-1234567890abcdef" not in str(redacted)
    assert "[REDACTED_SENSITIVE]" in str(redacted)


def test_user_callback_redaction() -> None:
    def custom_redact(value: Any) -> Any:  # noqa: ANN401
        if isinstance(value, dict) and "secret" in value:
            value["secret"] = "[CUSTOM_REDACTED]"  # noqa: S105
        return value  # noqa: ANN401

    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter, redact_callback=custom_redact)

    test_value = {"secret": "my_secret", "public": "data"}  # noqa: S105
    redacted = tracker._redact_value(test_value)[0]

    assert redacted["secret"] == "[CUSTOM_REDACTED]"
    assert redacted["public"] == "data"


def test_no_redaction_needed() -> None:
    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter)

    test_value = {"name": "John", "age": 30}
    redacted, was_redacted = tracker._redact_value(test_value)

    assert redacted == test_value
    assert was_redacted is False


def test_track_write_creates_context_event() -> None:
    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter)
    span_id = uuid4()

    tracker.track_write("user_id", "12345", "agent_1", span_id)

    assert len(tracker._context_events) == 1
    event = tracker._context_events[0]
    assert event.event_type == "context_write"
    assert event.context_key == "user_id"
    assert event.agent_id == "agent_1"
    assert event.value_hash is not None  # SHA-256 hash should be computed
    assert event.found is True


def test_track_read_creates_context_event() -> None:
    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter)
    span_id = uuid4()

    tracker.track_read("user_id", "agent_1", True, span_id)

    assert len(tracker._context_events) == 1
    event = tracker._context_events[0]
    assert event.event_type == "context_read"
    assert event.context_key == "user_id"
    assert event.agent_id == "agent_1"
    assert event.found is True


def test_track_miss_creates_context_event() -> None:
    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter)
    span_id = uuid4()

    tracker.track_read("nonexistent_key", "agent_1", False, span_id)

    assert len(tracker._context_events) == 1
    event = tracker._context_events[0]
    assert event.event_type == "context_miss"
    assert event.found is False


def test_get_context_snapshot() -> None:
    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter)

    tracker.track_write("key1", "value1", "agent_1")
    tracker.track_write("key2", "value2", "agent_2")

    snapshot = tracker.get_context_snapshot()

    assert snapshot == {"key1": "value1", "key2": "value2"}


def test_large_value_truncation() -> None:
    mock_exporter = Mock(spec=SpanExporter)
    tracker = ContextTracker(exporter=mock_exporter, max_value_size_mb=0.0001)  # 100 bytes

    # Create a 200 byte value (should be truncated)
    large_value = {"data": "x" * 200}

    tracker.track_write("large_key", large_value, "agent_1")

    event = tracker._context_events[0]
    assert event.value_size_bytes < 200  # Should be under 100 byte limit
    assert "truncated" in event.value_preview.lower() or "..." in event.value_preview
