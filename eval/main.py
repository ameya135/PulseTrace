from __future__ import annotations

import asyncio
import json
import logging
import os

import redis.asyncio as redis

from eval.pipeline import EvalPipeline
from eval.span_bridge import attach_payloads_from_data_field, span_from_stream_dict

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REDIS_URL = os.getenv("PULSETRACE_REDIS_URL", "redis://redis:6379/0")
EVAL_RESULTS_STREAM = os.getenv("PULSETRACE_EVAL_RESULTS_STREAM", "pt:stream:eval_results")


async def consume_spans(r: redis.Redis, pipeline: EvalPipeline) -> None:  # type: ignore[type-arg]
    last_id = "$"
    while True:
        try:
            results = await r.xread({"pt:stream:spans": last_id}, count=100, block=5000)
        except (redis.ConnectionError, OSError) as exc:
            logger.warning("Redis unavailable, retrying: %s", exc)
            await asyncio.sleep(2)
            continue
        for _, messages in results:
            for msg_id, data in messages:
                last_id = msg_id
                try:
                    raw_str = data.get("data", "{}")
                    raw = json.loads(raw_str)
                    span = span_from_stream_dict(raw)
                    if span is None:
                        logger.debug("Skipping unparseable span message %s", msg_id)
                        continue
                    attach_payloads_from_data_field(span, raw_str)
                    eval_results = await pipeline.evaluate(span)
                    for er in eval_results:
                        payload = er.model_dump(mode="json")
                        await r.xadd(
                            EVAL_RESULTS_STREAM,
                            {"data": json.dumps(payload, default=str)},
                            maxlen=100_000,
                            approximate=True,
                        )
                except Exception:
                    logger.exception("Failed to process span from stream")


async def main() -> None:
    r = redis.from_url(REDIS_URL, decode_responses=True)
    pipeline = EvalPipeline()
    logger.info("Eval engine started — consuming pt:stream:spans → %s", EVAL_RESULTS_STREAM)
    await consume_spans(r, pipeline)


if __name__ == "__main__":
    asyncio.run(main())
