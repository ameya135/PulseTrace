"""
Zero-downtime migration helpers: dual-write, backfill, read mode switch.

Environment:
- PULSETRACE_STORAGE_MODE: ``timescale`` | ``dual`` | ``clickhouse``
- PULSETRACE_DB_URL: PostgreSQL/Timescale URL (sync driver recommended for batch)
- PULSETRACE_CLICKHOUSE_URL: ClickHouse HTTP(S) URL
"""

from __future__ import annotations

import logging
import os
from typing import Any, Iterator

from storage.clickhouse_adapter import ClickHouseAdapter

logger = logging.getLogger(__name__)


def get_storage_mode() -> str:
    """Return current storage mode: timescale | dual | clickhouse."""
    return os.getenv("PULSETRACE_STORAGE_MODE", "timescale").strip().lower()


def should_dual_write_clickhouse() -> bool:
    mode = get_storage_mode()
    return mode in ("dual", "clickhouse")


def iter_spans_from_timescale(
    db_url: str | None,
    *,
    batch_size: int = 500,
) -> Iterator[list[dict[str, Any]]]:
    """
    Yield batches of span rows from TimescaleDB (sync psycopg2 or sqlalchemy).
    Requires ``psycopg2-binary`` or ``sqlalchemy`` + ``asyncpg`` sync path.
    """
    url = db_url or os.getenv("PULSETRACE_DB_URL", "")
    if not url:
        logger.warning("No PULSETRACE_DB_URL; backfill skipped")
        return
    try:
        import psycopg2
        from psycopg2.extras import RealDictCursor
    except ImportError:
        logger.warning("psycopg2 not installed; install psycopg2-binary for backfill")
        return

    sync_url = url.replace("postgresql+asyncpg://", "postgresql://", 1)
    conn = psycopg2.connect(sync_url)
    try:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute(
            """
            SELECT span_id, trace_id, parent_span_id, session_id, agent_id, agent_name,
                   agent_role, framework, operation_type, start_time, end_time, duration_ms,
                   input_tokens, output_tokens, model, cost_usd, input_payload, output_payload,
                   status, error_message, otel_attributes
            FROM spans ORDER BY start_time
            """
        )
        batch: list[dict[str, Any]] = []
        for row in cur:
            batch.append(dict(row))
            if len(batch) >= batch_size:
                yield batch
                batch = []
        if batch:
            yield batch
    finally:
        conn.close()


def backfill_spans_to_clickhouse(
    adapter: ClickHouseAdapter | None = None,
    *,
    db_url: str | None = None,
) -> int:
    """
    Copy all spans from TimescaleDB into ClickHouse.
    Returns total rows written.
    """
    ch = adapter or ClickHouseAdapter()
    if not ch.is_configured():
        logger.warning("ClickHouse not configured; backfill skipped")
        return 0
    total = 0
    for batch in iter_spans_from_timescale(db_url):
        result = ch.write_spans(batch)
        total += result.rows_written
        logger.info("Backfilled %s spans (total=%s)", result.rows_written, total)
    return total
