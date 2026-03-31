from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .exporter import SpanExporter
    from .models import Span


class AsyncSpanQueue:
    """
    Thread-safe async queue that flushes spans on a configurable interval
    or when the batch size reaches a maximum.
    Use this when multiple coroutines emit spans concurrently.
    """

    def __init__(
        self,
        exporter: SpanExporter,
        flush_interval_ms: int = 500,
        max_batch_size: int = 100,
    ) -> None:
        self._exporter = exporter
        self._interval = flush_interval_ms / 1000
        self._max_batch = max_batch_size
        self._queue: asyncio.Queue[Span] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._task = asyncio.ensure_future(self._flush_loop())

    async def enqueue(self, span: Span) -> None:
        await self._queue.put(span)
        if self._queue.qsize() >= self._max_batch:
            await self._flush()

    async def _flush(self) -> None:
        batch: list[Span] = []
        while not self._queue.empty():
            try:
                batch.append(self._queue.get_nowait())
            except asyncio.QueueEmpty:
                break
        for span in batch:
            self._exporter.export(span)

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            await self._flush()

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        await self._flush()
