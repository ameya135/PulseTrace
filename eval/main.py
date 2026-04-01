from __future__ import annotations

import asyncio
import json
import logging
import os

import redis.asyncio as redis

from eval.pipeline import EvalPipeline

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REDIS_URL = os.getenv("PULSETRACE_REDIS_URL", "redis://redis:6379/0")


async def consume_spans(r: redis.Redis, pipeline: EvalPipeline) -> None:  # type: ignore[type-arg]
    last_id = "$"
    while True:
        results = await r.xread({"pt:stream:spans": last_id}, count=100, block=100)
        for _, messages in results:
            for msg_id, data in messages:
                last_id = msg_id
                try:
                    span_data = json.loads(data.get("data", "{}"))
                    # Span deserialization happens here — in Phase 1 we log for now
                    logger.debug("Eval received span: %s", span_data.get("spanId"))
                except Exception as e:
                    logger.warning("Failed to process span: %s", e)


async def main() -> None:
    r = redis.from_url(REDIS_URL, decode_responses=True)
    pipeline = EvalPipeline()
    logger.info("Eval engine started — consuming pt:stream:spans")
    await consume_spans(r, pipeline)


if __name__ == "__main__":
    asyncio.run(main())
