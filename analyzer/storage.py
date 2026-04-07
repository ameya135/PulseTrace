from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

# Optional dual-write to ClickHouse (Phase 3). Install ``pulsetrace-storage`` / clickhouse-connect.
try:
    from storage.clickhouse_adapter import ClickHouseAdapter
    from storage.dual_writer import DualWriter
except ImportError:
    ClickHouseAdapter = None  # type: ignore[misc, assignment]
    DualWriter = None  # type: ignore[misc, assignment]

# Storage writer — writes AgentGraph snapshots to TimescaleDB
# Full SQLAlchemy implementation deferred to Task 1.10 integration.
# This module provides the interface; DB writes are no-ops until the API
# server's db.py session factory is wired in.


class GraphStorage:
    """Writes agent graph snapshots and events to TimescaleDB."""

    def __init__(self, db_url: str | None = None) -> None:
        self._db_url = db_url or os.getenv(
            "PULSETRACE_DB_URL",
            "postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace",
        )
        self._dual: Any | None = None
        if (
            DualWriter is not None
            and ClickHouseAdapter is not None
            and os.getenv("PULSETRACE_CLICKHOUSE_URL", "").strip()
        ):
            self._dual = DualWriter(clickhouse=ClickHouseAdapter())

    async def write_spans_dual(self, spans: list[dict[str, Any]]) -> None:
        """When ClickHouse is configured, also write spans to ClickHouse (non-blocking on CH errors)."""
        if self._dual is None:
            return
        await self._dual.write_spans(spans)

    async def write_agent_event(self, event: dict[str, Any]) -> None:
        """Write an AgentEvent row. No-op until DB session wired in."""
        logger.debug("GraphStorage.write_agent_event: %s", event)

    async def write_workflow_trace(self, trace: dict[str, Any]) -> None:
        """Write a WorkflowTrace row. No-op until DB session wired in."""
        logger.debug("GraphStorage.write_workflow_trace: %s", trace)
