"""
Python placeholder OTLP collector.
Accepts spans on HTTP :4318 and gRPC :4317, publishes to Redis Streams.
Target throughput: ~1,000 spans/sec (sufficient for Months 1–3).
"""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from .publisher import RedisStreamPublisher
from .receiver import OTLPHTTPReceiver

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SPANS_RECEIVED: Counter = Counter("spans_received_total", "Total spans received")
SPANS_DROPPED: Counter = Counter("spans_dropped_total", "Total spans dropped")

app = FastAPI(title="PulseTrace Collector (Python Placeholder)")

_publisher: RedisStreamPublisher | None = None
_receiver: OTLPHTTPReceiver | None = None


@app.on_event("startup")  # type: ignore[misc]
async def startup() -> None:
    global _publisher, _receiver
    redis_url = os.getenv("PULSETRACE_REDIS_URL", "redis://localhost:6379/0")
    _publisher = RedisStreamPublisher(redis_url=redis_url)
    _receiver = OTLPHTTPReceiver(publisher=_publisher)

    # Start gRPC receiver in background thread
    try:
        from .receiver_grpc import serve_grpc

        grpc_port = int(os.getenv("PULSETRACE_GRPC_PORT", "4317"))
        _grpc_server = serve_grpc(_publisher, port=grpc_port)
        logger.info("gRPC receiver started on :%d", grpc_port)
    except ImportError:
        logger.warning("grpcio not installed — gRPC receiver disabled")

    logger.info("Collector started — HTTP:4318 ready")


@app.post("/v1/traces")  # type: ignore[misc]
async def receive_traces(request: Request) -> Response:
    body = await request.json()
    await _receiver.handle_spans(body)  # type: ignore[union-attr]
    SPANS_RECEIVED.inc()
    return Response(status_code=200)


@app.get("/health")  # type: ignore[misc]
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "collector-placeholder"}


@app.get("/metrics")  # type: ignore[misc]
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
