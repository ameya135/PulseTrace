from __future__ import annotations

import asyncio
import json
import logging
import os

import redis.asyncio as redis

from eval.alert_utils import persist_evaluation_alert, persist_evaluation_result
from eval.circuit_breaker_engine import CircuitBreakerEngine
from eval.db_session import AsyncSessionLocal
from eval.pipeline import EvalPipeline
from eval.span_bridge import attach_payloads_from_data_field, span_from_stream_dict

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REDIS_URL = os.getenv("PULSETRACE_REDIS_URL", "redis://redis:6379/0")
EVAL_RESULTS_STREAM = os.getenv("PULSETRACE_EVAL_RESULTS_STREAM", "pt:stream:eval_results")


async def consume_spans(
    r: redis.Redis,  # type: ignore[type-arg]
    pipeline: EvalPipeline,
    breaker: CircuitBreakerEngine,
) -> None:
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
                        await persist_evaluation_result(er)
                        await persist_evaluation_alert(r, span, er)
                        payload = er.model_dump(mode="json")
                        await r.xadd(
                            EVAL_RESULTS_STREAM,
                            {"data": json.dumps(payload, default=str)},
                            maxlen=100_000,
                            approximate=True,
                        )
                        er_dict = dict(payload)
                        er_dict["agent_id"] = span.agent_id
                        er_dict["session_id"] = str(span.session_id)
                        er_dict["trace_id"] = str(span.trace_id)
                        await breaker.evaluate_eval_result(er_dict)
                except Exception:
                    logger.exception("Failed to process span from stream")


async def main() -> None:
    r = redis.from_url(REDIS_URL, decode_responses=True)
    pipeline = EvalPipeline()
    breaker = CircuitBreakerEngine(redis_client=r, db_session_factory=AsyncSessionLocal)
    logger.info(
        "Eval engine started — consuming pt:stream:spans → %s (circuit breaker + alerts)",
        EVAL_RESULTS_STREAM,
    )
    await consume_spans(r, pipeline, breaker)


if __name__ == "__main__":
    asyncio.run(main())
