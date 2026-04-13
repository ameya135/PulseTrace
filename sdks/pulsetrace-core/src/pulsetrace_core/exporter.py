from __future__ import annotations

import atexit
import json
import logging
import os
import queue
import threading
import time
import urllib.request
from abc import ABC, abstractmethod

from .models import Span

logger = logging.getLogger(__name__)


class SpanExporter(ABC):
    @abstractmethod
    def export(self, span: Span) -> None: ...


class OTLPHTTPExporter(SpanExporter):
    """HTTP/JSON OTLP exporter to Go collector :4318. Fire-and-forget."""

    def __init__(self, endpoint: str | None = None) -> None:
        base = endpoint or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
        # Accept legacy configs that included `/v1/traces` in the base URL.
        self._endpoint = str(base).rstrip("/").removesuffix("/v1/traces")
        self._logged_unreachable = False

    def export(self, span: Span) -> None:
        self.export_many([span])

    def export_many(self, spans: list[Span]) -> None:
        """POST one OTLP payload containing all spans (empty list is a no-op)."""
        if not spans:
            return
        url = f"{self._endpoint.rstrip('/')}/v1/traces"
        payload = self._spans_to_otlp(spans)
        data = json.dumps(payload).encode()
        req = urllib.request.Request(  # noqa: S310
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req, timeout=10)  # noqa: S310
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
                    "OTLP export failed for batch of %d span(s)",
                    len(spans),
                )
            raise

    def _spans_to_otlp(self, spans: list[Span]) -> dict[str, object]:
        otlp_spans: list[dict[str, object]] = []
        for span in spans:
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
            otlp_spans.append(
                {
                    "traceId": span.trace_id.hex,
                    "spanId": span.span_id.hex[:16],
                    "parentSpanId": (span.parent_span_id.hex[:16] if span.parent_span_id else ""),
                    "name": f"{span.agent_name}.{span.operation_type}",
                    "startTimeUnixNano": int(span.start_time.timestamp() * 1e9),
                    "endTimeUnixNano": (
                        int(span.end_time.timestamp() * 1e9) if span.end_time else 0
                    ),
                    "status": {"code": 2 if span.status == "error" else 1},
                    "attributes": [{"key": k, "value": {"stringValue": str(v)}} for k, v in attrs],
                }
            )
        return {
            "resourceSpans": [
                {
                    "scopeSpans": [
                        {
                            "spans": otlp_spans,
                        }
                    ]
                }
            ]
        }

    def _span_to_otlp(self, span: Span) -> dict[str, object]:
        """Convert PulseTrace Span to OTLP JSON format using pt.* attribute mapping."""
        return self._spans_to_otlp([span])


class BatchExporter(SpanExporter):
    """
    Buffers spans and POSTs merged OTLP batches with exponential backoff retry.

    Flush when batch size >= ``max_batch`` or ``flush_ms`` elapses.
    """

    def __init__(
        self,
        inner: OTLPHTTPExporter,
        *,
        max_batch: int | None = None,
        flush_ms: int | None = None,
        max_queue: int | None = None,
        retries: int | None = None,
    ) -> None:
        self._inner = inner
        self._max_batch = max_batch or int(os.getenv("PULSETRACE_EXPORT_BATCH_SIZE", "50"))
        _flush_ms_env = int(os.getenv("PULSETRACE_EXPORT_FLUSH_MS", "500"))
        self._flush_s = (flush_ms or _flush_ms_env) / 1000.0
        self._max_queue = max_queue or int(os.getenv("PULSETRACE_EXPORT_QUEUE_MAX", "1000"))
        self._retries = retries or int(os.getenv("PULSETRACE_EXPORT_RETRIES", "3"))
        self._q: queue.Queue[Span | None] = queue.Queue(maxsize=self._max_queue)
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._worker, name="pulsetrace-batch-exporter", daemon=True
        )
        self._thread.start()
        atexit.register(self._atexit_flush)

    def export(self, span: Span) -> None:
        try:
            self._q.put_nowait(span)
        except queue.Full:
            try:
                _ = self._q.get_nowait()
                logger.warning(
                    "OTLP batch queue full (%d); dropped oldest span to make room",
                    self._max_queue,
                )
            except queue.Empty:
                pass
            try:
                self._q.put_nowait(span)
            except queue.Full:
                logger.warning("OTLP batch queue still full; dropping span")

    def _send_with_retry(self, batch: list[Span]) -> None:
        delays = (0.1, 0.5, 2.0)
        last_err: Exception | None = None
        for attempt in range(self._retries):
            try:
                self._inner.export_many(batch)
                return
            except Exception as e:
                last_err = e
                if attempt < self._retries - 1:
                    time.sleep(delays[min(attempt, len(delays) - 1)])
        logger.warning(
            "OTLP batch export failed after %d attempts (%d spans): %s",
            self._retries,
            len(batch),
            last_err,
        )

    def _worker(self) -> None:
        batch: list[Span] = []
        next_deadline = time.monotonic() + self._flush_s
        while not self._stop.is_set():
            timeout = max(0.001, next_deadline - time.monotonic())
            try:
                item = self._q.get(timeout=timeout)
            except queue.Empty:
                if batch:
                    self._send_with_retry(batch)
                    batch = []
                next_deadline = time.monotonic() + self._flush_s
                continue
            if item is None:
                if batch:
                    self._send_with_retry(batch)
                    batch = []
                break
            batch.append(item)
            if len(batch) >= self._max_batch:
                self._send_with_retry(batch)
                batch = []
                next_deadline = time.monotonic() + self._flush_s
        if batch:
            self._send_with_retry(batch)

    def _atexit_flush(self) -> None:
        self._stop.set()
        try:
            self._q.put_nowait(None)
        except queue.Full:
            pass
        self._thread.join(timeout=15.0)
        # Drain any remaining spans if worker exited early
        tail: list[Span] = []
        while True:
            try:
                s = self._q.get_nowait()
            except queue.Empty:
                break
            if s is not None:
                tail.append(s)
        if tail:
            self._send_with_retry(tail)
