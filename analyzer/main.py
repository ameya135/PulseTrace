from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

import redis.asyncio as redis

from analyzer.graph import GraphBuilder
from analyzer.storage import GraphStorage

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REDIS_URL = os.getenv("PULSETRACE_REDIS_URL", "redis://redis:6379/0")


async def consume_spans(
    r: redis.Redis[Any],
    graph_builder: GraphBuilder,
) -> None:
    last_id = "$"
    while True:
        results = await r.xread({"pt:stream:spans": last_id}, count=100, block=100)
        for _, messages in results:
            for msg_id, data in messages:
                last_id = msg_id
                await graph_builder.process_span(dict(data))


async def consume_events(
    r: redis.Redis[Any],
    graph_builder: GraphBuilder,
) -> None:
    last_id = "$"
    while True:
        results = await r.xread({"pt:stream:events": last_id}, count=100, block=100)
        for _, messages in results:
            for msg_id, data in messages:
                last_id = msg_id
                await graph_builder.process_event(dict(data))


async def main() -> None:
    storage = GraphStorage()
    r = redis.from_url(REDIS_URL, decode_responses=True)
    gb = GraphBuilder(storage=storage, redis_client=r)
    logger.info(
        "Analyzer started — consuming pt:stream:spans and pt:stream:events; "
        "persisting to TimescaleDB"
    )
    try:
        await asyncio.gather(consume_spans(r, gb), consume_events(r, gb))
    finally:
        await storage.close()
        await r.close()


if __name__ == "__main__":
    asyncio.run(main())
