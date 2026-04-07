"""Dual-write to primary (TimescaleDB / in-process) and ClickHouse."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

from storage.clickhouse_adapter import ClickHouseAdapter, WriteResult

logger = logging.getLogger(__name__)


@dataclass
class WriteStatus:
    """Per-backend status after a dual write."""

    timescale_ok: bool = True
    clickhouse_ok: bool = True
    timescale_error: str | None = None
    clickhouse_error: str | None = None
    clickhouse_rows: int = 0


class PrimarySpanWriter(Protocol):
    async def __call__(self, spans: list[dict[str, Any]]) -> None: ...


class PrimaryEvaluationWriter(Protocol):
    async def __call__(self, results: list[dict[str, Any]]) -> None: ...


@dataclass
class DualWriter:
    """
    Writes spans to a primary async handler and optionally to ClickHouse.
    ClickHouse failures are logged and do not fail the primary path.
    """

    clickhouse: ClickHouseAdapter | None = None
    primary_write_spans: Callable[[list[dict[str, Any]]], Awaitable[None]] | None = None
    primary_write_evaluations: Callable[[list[dict[str, Any]]], Awaitable[None]] | None = None

    async def write_spans(
        self,
        spans: list[dict[str, Any]],
    ) -> WriteStatus:
        status = WriteStatus()

        async def _primary() -> None:
            if self.primary_write_spans is None:
                return
            await self.primary_write_spans(spans)

        async def _ch() -> WriteResult | None:
            if self.clickhouse is None or not self.clickhouse.is_configured():
                return None
            try:
                # clickhouse-connect is sync; run in executor to avoid blocking loop
                loop = asyncio.get_event_loop()
                return await loop.run_in_executor(
                    None,
                    lambda: self.clickhouse.write_spans(spans),  # type: ignore[union-attr]
                )
            except Exception as e:
                logger.warning("ClickHouse write_spans failed: %s", e)
                status.clickhouse_ok = False
                status.clickhouse_error = str(e)
                return None

        try:
            await _primary()
        except Exception as e:
            status.timescale_ok = False
            status.timescale_error = str(e)
            logger.exception("Primary write_spans failed: %s", e)

        ch_result = await _ch()
        if ch_result is not None:
            status.clickhouse_rows = ch_result.rows_written

        return status

    async def write_evaluation_results(
        self,
        results: list[dict[str, Any]],
    ) -> WriteStatus:
        status = WriteStatus()

        async def _primary() -> None:
            if self.primary_write_evaluations is None:
                return
            await self.primary_write_evaluations(results)

        async def _ch() -> WriteResult | None:
            if self.clickhouse is None or not self.clickhouse.is_configured():
                return None
            try:
                loop = asyncio.get_event_loop()
                return await loop.run_in_executor(
                    None,
                    lambda: self.clickhouse.write_evaluation_results(results),  # type: ignore[union-attr]
                )
            except Exception as e:
                logger.warning("ClickHouse write_evaluation_results failed: %s", e)
                status.clickhouse_ok = False
                status.clickhouse_error = str(e)
                return None

        try:
            await _primary()
        except Exception as e:
            status.timescale_ok = False
            status.timescale_error = str(e)
            logger.exception("Primary write_evaluation_results failed: %s", e)

        ch_result = await _ch()
        if ch_result is not None:
            status.clickhouse_rows = ch_result.rows_written

        return status
