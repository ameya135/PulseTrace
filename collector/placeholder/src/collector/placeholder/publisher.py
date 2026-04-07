from __future__ import annotations

import asyncio
import json

import redis.asyncio as redis


class RedisStreamPublisher:
    def __init__(self, redis_url: str = "redis://localhost:6379/0") -> None:
        self._redis = redis.from_url(redis_url)  # noqa: F841
        self._async_loop: asyncio.AbstractEventLoop | None = None

    def bind_async_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Bind the FastAPI / main asyncio loop for cross-thread gRPC publish."""
        self._async_loop = loop

    def publish_blocking(self, spans: list[dict[str, object]], *, timeout: float = 120.0) -> None:
        """Called from gRPC thread: schedule async publish on the bound loop."""
        if self._async_loop is None:
            raise RuntimeError("RedisStreamPublisher.bind_async_loop() must be called from app startup")
        fut = asyncio.run_coroutine_threadsafe(self.publish(spans), self._async_loop)
        fut.result(timeout=timeout)

    async def publish(self, spans: list[dict[str, object]]) -> None:
        for span in spans:
            await self._redis.xadd(
                "pt:stream:spans",
                {"data": json.dumps(span)},
                maxlen=100_000,
                approximate=True,
            )
