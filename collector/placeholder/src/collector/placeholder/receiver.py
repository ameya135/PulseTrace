from __future__ import annotations

import asyncio
import logging
from typing import Protocol

logger = logging.getLogger(__name__)


class SpanPublisher(Protocol):
    async def publish(self, spans: list[dict[str, object]]) -> None: ...


class OTLPHTTPReceiver:
    def __init__(
        self,
        publisher: SpanPublisher,
        batch_window_ms: int = 100,
        max_batch_size: int = 500,
    ) -> None:
        self._publisher = publisher
        self._batch_window = batch_window_ms / 1000
        self._max_batch = max_batch_size
        self._pending: list[dict[str, object]] = []
        self._lock = asyncio.Lock()
        asyncio.ensure_future(self._flush_loop())

    async def handle_spans(self, payload: dict[str, object]) -> None:
        spans = self._extract_spans(payload)
        if not spans:
            return
        async with self._lock:
            self._pending.extend(spans)
            if len(self._pending) >= self._max_batch:
                await self._flush()

    def _extract_spans(self, payload: dict[str, object]) -> list[dict[str, object]]:
        try:
            spans: list[dict[str, object]] = []
            resource_spans = payload.get("resourceSpans", [])
            if not isinstance(resource_spans, list):
                return spans
            for rs in resource_spans:
                if not isinstance(rs, dict):
                    continue
                scope_spans = rs.get("scopeSpans", [])
                if not isinstance(scope_spans, list):
                    continue
                for ss in scope_spans:
                    if not isinstance(ss, dict):
                        continue
                    raw_spans = ss.get("spans", [])
                    if not isinstance(raw_spans, list):
                        continue
                    for s in raw_spans:
                        if not isinstance(s, dict):
                            continue
                        if not all(k in s for k in ("traceId", "spanId", "name")):
                            logger.warning("Dropping malformed span: missing required fields")
                            continue
                        spans.append(s)
            return spans
        except Exception as e:
            logger.error("Failed to parse OTLP payload: %s", e)
            return []

    async def _flush(self) -> None:
        if not self._pending:
            return
        batch = self._pending[:]
        self._pending.clear()
        await self._publisher.publish(batch)

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(self._batch_window)
            async with self._lock:
                await self._flush()
