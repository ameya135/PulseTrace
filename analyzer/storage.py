from __future__ import annotations

# ruff: noqa: E501
import json
import logging
import os
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

logger = logging.getLogger(__name__)

# Optional dual-write to ClickHouse (Phase 3). Install ``pulsetrace-storage`` / clickhouse-connect.
try:
    from storage.clickhouse_adapter import ClickHouseAdapter
    from storage.dual_writer import DualWriter
except ImportError:
    ClickHouseAdapter = None  # type: ignore[misc, assignment]
    DualWriter = None  # type: ignore[misc, assignment]


def _normalize_async_db_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


class GraphStorage:
    """Writes spans, workflow trace aggregates, and agent graph snapshots to TimescaleDB."""

    def __init__(self, db_url: str | None = None) -> None:
        fallback = "postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace"
        if db_url:
            raw = db_url
        else:
            raw = os.getenv("PULSETRACE_DB_URL", fallback) or fallback
        self._db_url = _normalize_async_db_url(raw)
        self._engine = create_async_engine(self._db_url, pool_size=5, max_overflow=10)
        self._session_factory = async_sessionmaker(
            self._engine, class_=AsyncSession, expire_on_commit=False
        )
        self._dual: Any | None = None
        if (
            DualWriter is not None
            and ClickHouseAdapter is not None
            and os.getenv("PULSETRACE_CLICKHOUSE_URL", "").strip()
        ):
            self._dual = DualWriter(clickhouse=ClickHouseAdapter())

    async def close(self) -> None:
        await self._engine.dispose()

    async def write_spans_dual(self, spans: list[dict[str, Any]]) -> None:
        """When ClickHouse is configured, also write spans to ClickHouse (non-blocking on CH errors)."""
        if self._dual is None:
            return
        await self._dual.write_spans(spans)

    async def write_span_row(self, row: dict[str, Any]) -> bool:
        """Insert one span row (OTLP-derived). Idempotent on (span_id, start_time).

        Returns True if a new row was inserted, False if a conflict skipped the insert.
        """
        async with self._session_factory() as session:
            res = await session.execute(
                text("""
                    INSERT INTO spans (
                        span_id, trace_id, parent_span_id, session_id, agent_id, agent_name, agent_role,
                        framework, operation_type, start_time, end_time, duration_ms,
                        input_tokens, output_tokens, model, cost_usd, status, error_message, otel_attributes
                    ) VALUES (
                        :span_id, :trace_id, :parent_span_id, :session_id, :agent_id, :agent_name, :agent_role,
                        :framework, :operation_type, :start_time, :end_time, :duration_ms,
                        :input_tokens, :output_tokens, :model, :cost_usd, :status, :error_message,
                        CAST(:otel_attributes AS jsonb)
                    )
                    ON CONFLICT (span_id, start_time) DO NOTHING
                """),
                {
                    "span_id": row["span_id"],
                    "trace_id": row["trace_id"],
                    "parent_span_id": row.get("parent_span_id"),
                    "session_id": row["session_id"],
                    "agent_id": row["agent_id"],
                    "agent_name": row["agent_name"],
                    "agent_role": row.get("agent_role"),
                    "framework": row["framework"],
                    "operation_type": row["operation_type"],
                    "start_time": row["start_time"],
                    "end_time": row.get("end_time"),
                    "duration_ms": row.get("duration_ms"),
                    "input_tokens": row.get("input_tokens"),
                    "output_tokens": row.get("output_tokens"),
                    "model": row.get("model"),
                    "cost_usd": row.get("cost_usd"),
                    "status": row["status"],
                    "error_message": row.get("error_message"),
                    "otel_attributes": row.get("otel_attributes") or "{}",
                },
            )
            await session.commit()
        inserted = (res.rowcount or 0) > 0  # type: ignore[attr-defined]
        if inserted:
            await self.write_spans_dual([row])
        return inserted

    async def insert_workflow_trace(
        self,
        *,
        trace_id: UUID,
        session_id: UUID,
        workflow_name: str | None,
        start_time: datetime,
        end_time: datetime | None,
        duration_ms: float | None,
        total_cost_usd: float,
        total_input_tokens: int,
        total_output_tokens: int,
        agent_count: int,
        span_count: int,
        status: str,
    ) -> None:
        async with self._session_factory() as session:
            await session.execute(
                text("""
                    INSERT INTO workflow_traces (
                        trace_id, session_id, workflow_name, start_time, end_time, duration_ms,
                        total_cost_usd, total_input_tokens, total_output_tokens, agent_count, span_count, status
                    ) VALUES (
                        :trace_id, :session_id, :workflow_name, :start_time, :end_time, :duration_ms,
                        :total_cost_usd, :total_input_tokens, :total_output_tokens, :agent_count, :span_count, :status
                    )
                """),
                {
                    "trace_id": trace_id,
                    "session_id": session_id,
                    "workflow_name": workflow_name,
                    "start_time": start_time,
                    "end_time": end_time,
                    "duration_ms": duration_ms,
                    "total_cost_usd": total_cost_usd,
                    "total_input_tokens": total_input_tokens,
                    "total_output_tokens": total_output_tokens,
                    "agent_count": agent_count,
                    "span_count": span_count,
                    "status": status,
                },
            )
            await session.commit()

    async def update_workflow_trace(
        self,
        *,
        trace_id: UUID,
        workflow_start_time: datetime,
        end_time: datetime | None,
        duration_ms: float | None,
        cost_delta: float,
        input_tokens_delta: int,
        output_tokens_delta: int,
        agent_count: int,
        span_count_delta: int,
        status: str,
    ) -> None:
        async with self._session_factory() as session:
            await session.execute(
                text("""
                    UPDATE workflow_traces SET
                        end_time = CASE
                            WHEN CAST(:end_time AS timestamptz) IS NULL THEN end_time
                            WHEN end_time IS NULL THEN CAST(:end_time AS timestamptz)
                            ELSE GREATEST(end_time, CAST(:end_time AS timestamptz))
                        END,
                        duration_ms = CASE
                            WHEN CAST(:duration_ms AS double precision) IS NULL THEN duration_ms
                            ELSE CAST(:duration_ms AS double precision)
                        END,
                        total_cost_usd = total_cost_usd + :cost_delta,
                        total_input_tokens = total_input_tokens + :input_tokens_delta,
                        total_output_tokens = total_output_tokens + :output_tokens_delta,
                        agent_count = GREATEST(agent_count, :agent_count),
                        span_count = span_count + :span_count_delta,
                        status = CASE
                            WHEN :status = 'failed' THEN 'failed'
                            ELSE status
                        END
                    WHERE trace_id = :trace_id AND start_time = :workflow_start_time
                """),
                {
                    "trace_id": trace_id,
                    "workflow_start_time": workflow_start_time,
                    "end_time": end_time,
                    "duration_ms": duration_ms,
                    "cost_delta": cost_delta,
                    "input_tokens_delta": input_tokens_delta,
                    "output_tokens_delta": output_tokens_delta,
                    "agent_count": agent_count,
                    "span_count_delta": span_count_delta,
                    "status": status,
                },
            )
            await session.commit()

    async def write_agent_graph_snapshot(
        self,
        *,
        session_id: UUID,
        trace_id: UUID,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        has_cycle: bool,
        cycle_paths: list[list[str]],
    ) -> None:
        async with self._session_factory() as session:
            await session.execute(
                text("""
                    INSERT INTO agent_graphs (
                        graph_id, session_id, trace_id, nodes, edges, has_cycle, cycle_paths, last_updated
                    ) VALUES (
                        gen_random_uuid(), :session_id, :trace_id,
                        CAST(:nodes AS jsonb), CAST(:edges AS jsonb), :has_cycle,
                        CAST(:cycle_paths AS jsonb), NOW()
                    )
                """),
                {
                    "session_id": session_id,
                    "trace_id": trace_id,
                    "nodes": json.dumps(nodes),
                    "edges": json.dumps(edges),
                    "has_cycle": has_cycle,
                    "cycle_paths": json.dumps(cycle_paths),
                },
            )
            await session.commit()

    async def get_agent_evaluation_scores(self, trace_id: UUID) -> dict[str, dict[str, float]]:
        """Return average evaluation scores grouped by agent and evaluation type."""
        async with self._session_factory() as session:
            rows = await session.execute(
                text("""
                    SELECT s.agent_id,
                           er.evaluation_type,
                           AVG(er.score)::double precision AS avg_score
                    FROM evaluation_results er
                    JOIN spans s ON s.span_id = er.span_id
                    WHERE er.trace_id = :trace_id
                    GROUP BY s.agent_id, er.evaluation_type
                """),
                {"trace_id": trace_id},
            )
        scores: dict[str, dict[str, float]] = {}
        for row in rows.mappings():
            agent_id = str(row["agent_id"])
            scores.setdefault(agent_id, {})[str(row["evaluation_type"])] = float(
                row["avg_score"] or 0.0
            )
        return scores

    async def insert_operational_alert(
        self,
        *,
        alert_id: UUID | None = None,
        session_id: UUID | None,
        trace_id: UUID | None,
        alert_type: str,
        severity: str,
        message: str,
        source: str,
        payload: dict[str, Any] | None = None,
        llm_free: bool = True,
        resolved: bool = False,
        timestamp: datetime | None = None,
    ) -> UUID:
        """Persist a row to ``operational_alerts`` (hypertable)."""
        aid = alert_id or uuid4()
        ts = timestamp or datetime.now(tz=UTC)
        pl = payload or {}
        async with self._session_factory() as session:
            await session.execute(
                text("""
                    INSERT INTO operational_alerts (
                        alert_id, session_id, trace_id, alert_type, severity, message,
                        source, payload, llm_free, resolved, "timestamp"
                    ) VALUES (
                        :alert_id, :session_id, :trace_id, :alert_type, :severity, :message,
                        :source, CAST(:payload AS jsonb), :llm_free, :resolved, :ts
                    )
                """),
                {
                    "alert_id": aid,
                    "session_id": session_id,
                    "trace_id": trace_id,
                    "alert_type": alert_type,
                    "severity": severity,
                    "message": message,
                    "source": source,
                    "payload": json.dumps(pl),
                    "llm_free": llm_free,
                    "resolved": resolved,
                    "ts": ts,
                },
            )
            await session.commit()
        return aid

    async def write_agent_event(self, event: dict[str, Any]) -> None:
        """Optional: persist lifecycle events to agent_events (not required for dashboard MVP)."""
        logger.debug("GraphStorage.write_agent_event (no DB row): %s", event)

    async def write_workflow_trace(self, trace: dict[str, Any]) -> None:
        """Legacy hook — prefer insert_workflow_trace / update_workflow_trace."""
        logger.debug("GraphStorage.write_workflow_trace (legacy): %s", trace)
