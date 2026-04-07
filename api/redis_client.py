from __future__ import annotations

import os

import redis.asyncio as redis

REDIS_URL = os.getenv("PULSETRACE_REDIS_URL", "redis://redis:6379/0")
_client: redis.Redis | None = None  # type: ignore[type-arg]


def get_redis() -> redis.Redis:  # type: ignore[type-arg]
    global _client
    if _client is None:
        _client = redis.from_url(REDIS_URL, decode_responses=True)
    return _client
