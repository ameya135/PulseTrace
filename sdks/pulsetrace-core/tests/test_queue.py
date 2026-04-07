import asyncio
from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

from pulsetrace_core.models import Span
from pulsetrace_core.queue import AsyncSpanQueue


def make_span() -> Span:
    return Span(
        span_id=uuid4(),
        trace_id=uuid4(),
        session_id=uuid4(),
        agent_id="a",
        agent_name="A",
        framework="custom",
        operation_type="llm_call",
        start_time=datetime.now(tz=UTC),
    )


async def test_queue_flushes_on_interval() -> None:
    mock_exporter = MagicMock()
    queue = AsyncSpanQueue(exporter=mock_exporter, flush_interval_ms=50)
    await queue.start()
    await queue.enqueue(make_span())
    await asyncio.sleep(0.1)
    mock_exporter.export.assert_called_once()
    await queue.stop()


async def test_queue_flushes_at_max_batch() -> None:
    mock_exporter = MagicMock()
    queue = AsyncSpanQueue(exporter=mock_exporter, flush_interval_ms=10000, max_batch_size=3)
    await queue.start()
    for _ in range(3):
        await queue.enqueue(make_span())
    assert mock_exporter.export.call_count == 3
    await queue.stop()
