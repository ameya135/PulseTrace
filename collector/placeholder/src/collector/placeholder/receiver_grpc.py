from __future__ import annotations

import asyncio
import logging
from concurrent import futures
from typing import TYPE_CHECKING

import grpc
from opentelemetry.proto.collector.trace.v1 import (
    trace_service_pb2,
    trace_service_pb2_grpc,
)

if TYPE_CHECKING:
    from .receiver import SpanPublisher

logger = logging.getLogger(__name__)


class OTLPGRPCReceiver(trace_service_pb2_grpc.TraceServiceServicer):  # type: ignore[misc]
    def __init__(self, publisher: SpanPublisher) -> None:
        self._publisher = publisher

    def export(  # noqa: N802
        self,
        request: trace_service_pb2.ExportTraceServiceRequest,
        context: grpc.ServicerContext,
    ) -> trace_service_pb2.ExportTraceServiceResponse:
        spans: list[dict[str, object]] = []
        for rs in request.resource_spans:
            for ss in rs.scope_spans:
                for s in ss.spans:
                    spans.append(
                        {
                            "traceId": s.trace_id.hex(),
                            "spanId": s.span_id.hex(),
                            "name": s.name,
                            "startTimeUnixNano": s.start_time_unix_nano,
                            "attributes": [
                                {"key": a.key, "value": {"stringValue": a.value.string_value}}
                                for a in s.attributes
                            ],
                        }
                    )
        if spans:
            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(self._publisher.publish(spans))
            finally:
                loop.close()
        return trace_service_pb2.ExportTraceServiceResponse()


def serve_grpc(publisher: SpanPublisher, port: int = 4317) -> grpc.Server:
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    trace_service_pb2_grpc.add_TraceServiceServicer_to_server(OTLPGRPCReceiver(publisher), server)
    server.add_insecure_port(f"[::]:{port}")
    server.start()
    return server
