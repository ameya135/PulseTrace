from __future__ import annotations

import json

import redis.asyncio as redis


class RedisStreamPublisher:
    def __init__(self, redis_url: str = "redis://localhost:6379/0") -> None:
        self._redis = redis.from_url(redis_url)  # noqa: F841

    async def publish(self, spans: list[dict[str, object]]) -> None:
        for span in spans:
            await self._redis.xadd(
                "pt:stream:spans",
                {"data": json.dumps(span)},
                maxlen=100_000,
                approximate=True,
            )
