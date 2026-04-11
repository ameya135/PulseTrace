from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod

from .models import Span

logger = logging.getLogger(__name__)


class SpanExporter(ABC):
    @abstractmethod
    def export(self, span: Span) -> None: ...


class OTLPHTTPExporter(SpanExporter):
    """HTTP/JSON OTLP exporter to Go collector :4318. Fire-and-forget."""

    def __init__(self, endpoint: str | None = None) -> None:
        self._endpoint = endpoint or os.getenv(
            "OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318"
        )
        self._logged_unreachable = False

    def export(self, span: Span) -> None:
        import json
        import urllib.request

        url = f"{self._endpoint}/v1/traces"
        payload = self._span_to_otlp(span)
        data = json.dumps(payload).encode()
        req = urllib.request.Request(  # noqa: S310
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req, timeout=2)  # noqa: S310
        except Exception as e:
            if not self._logged_unreachable:
                self._logged_unreachable = True
                logger.warning(
                    "OTLP HTTP export failed to %s (%s). "
                    "Start a collector or point OTEL_EXPORTER_OTLP_ENDPOINT elsewhere; "
                    "enable DEBUG logging on pulsetrace_core.exporter for per-span lines.",
                    url,
                    e,
                )
            else:
                logger.debug(
                    "OTLP export failed for span %s (trace %s)",
                    span.span_id,
                    span.trace_id,
                )

    def _span_to_otlp(self, span: Span) -> dict[str, object]:
        """Convert PulseTrace Span to OTLP JSON format using pt.* attribute mapping."""
        attrs: list[tuple[str, object]] = list(span.otel_attributes.items())
        attrs += [
            ("pt.agent.id", span.agent_id),
            ("pt.agent.name", span.agent_name),
            ("pt.agent.framework", span.framework),
            ("pt.session.id", str(span.session_id)),
            ("gen_ai.request.model", span.model or ""),
            ("gen_ai.usage.input_tokens", span.input_tokens or 0),
            ("gen_ai.usage.output_tokens", span.output_tokens or 0),
            ("pt.cost.usd", span.cost_usd or 0.0),
        ]
        return {
            "resourceSpans": [
                {
                    "scopeSpans": [
                        {
                            "spans": [
                                {
                                    "traceId": span.trace_id.hex,
                                    "spanId": span.span_id.hex[:16],
                                    "parentSpanId": (
                                        span.parent_span_id.hex[:16] if span.parent_span_id else ""
                                    ),
                                    "name": f"{span.agent_name}.{span.operation_type}",
                                    "startTimeUnixNano": int(span.start_time.timestamp() * 1e9),
                                    "endTimeUnixNano": (
                                        int(span.end_time.timestamp() * 1e9) if span.end_time else 0
                                    ),
                                    "status": {"code": 2 if span.status == "error" else 1},
                                    "attributes": [
                                        {"key": k, "value": {"stringValue": str(v)}}
                                        for k, v in attrs
                                    ],
                                }
                            ]
                        }
                    ]
                }
            ]
        }
