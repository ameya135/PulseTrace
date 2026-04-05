from datetime import UTC, datetime
from uuid import uuid4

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
