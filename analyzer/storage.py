from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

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

    async def write_agent_event(self, event: dict[str, Any]) -> None:
        """Write an AgentEvent row. No-op until DB session wired in."""
        logger.debug("GraphStorage.write_agent_event: %s", event)

    async def write_workflow_trace(self, trace: dict[str, Any]) -> None:
        """Write a WorkflowTrace row. No-op until DB session wired in."""
        logger.debug("GraphStorage.write_workflow_trace: %s", trace)
