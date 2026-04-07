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
_grpc_server: object | None = None


@app.on_event("startup")  # type: ignore[misc]
async def startup() -> None:
    global _publisher, _receiver, _grpc_server
    import asyncio

    redis_url = os.getenv("PULSETRACE_REDIS_URL", "redis://localhost:6379/0")
    _publisher = RedisStreamPublisher(redis_url=redis_url)
    _publisher.bind_async_loop(asyncio.get_running_loop())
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
    content_type = request.headers.get("content-type", "").lower()
    if "application/x-protobuf" in content_type or "application/protobuf" in content_type:
        raw = await request.body()
        try:
            from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (  # type: ignore[import-not-found]
                ExportTraceServiceRequest,
            )

            pb_req = ExportTraceServiceRequest()
            pb_req.ParseFromString(raw)
            body = _export_trace_request_to_json_payload(pb_req)
        except Exception as exc:
            logger.warning("OTLP protobuf decode failed: %s", exc)
            SPANS_DROPPED.inc()
            return Response(status_code=400, content=b"invalid protobuf OTLP payload")
    else:
        body = await request.json()
    await _receiver.handle_spans(body)  # type: ignore[union-attr]
    SPANS_RECEIVED.inc()
    return Response(status_code=200)


def _export_trace_request_to_json_payload(pb_req: object) -> dict[str, object]:
    """Convert OTLP ExportTraceServiceRequest to JSON-style dict for OTLPHTTPReceiver."""
    resource_spans: list[dict[str, object]] = []
    for rs in pb_req.resource_spans:  # type: ignore[attr-defined]
        scope_spans: list[dict[str, object]] = []
        for ss in rs.scope_spans:
            spans: list[dict[str, object]] = []
            for s in ss.spans:
                attrs: list[dict[str, object]] = []
                for a in s.attributes:
                    attrs.append(
                        {
                            "key": a.key,
                            "value": {"stringValue": a.value.string_value or str(a.value)},
                        }
                    )
                spans.append(
                    {
                        "traceId": s.trace_id.hex(),
                        "spanId": s.span_id.hex(),
                        "name": s.name,
                        "attributes": attrs,
                    }
                )
            scope_spans.append({"spans": spans})
        resource_spans.append({"scopeSpans": scope_spans})
    return {"resourceSpans": resource_spans}


@app.get("/health")  # type: ignore[misc]
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "collector-placeholder"}


@app.get("/metrics")  # type: ignore[misc]
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
