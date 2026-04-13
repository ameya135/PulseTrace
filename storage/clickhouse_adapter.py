"""ClickHouse client adapter for span and evaluation dual-write."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


@dataclass
class WriteResult:
    """Result of a batch write operation."""

    rows_written: int
    backend: str = "clickhouse"


class ClickHouseAdapter:
    """
    Writes spans and evaluation_results to ClickHouse (MergeTree).
    Uses PULSETRACE_CLICKHOUSE_URL when set, e.g. clickhouse://localhost:8123/pulsetrace
    """

    _SPANS_COLS = [
        "span_id",
        "trace_id",
        "parent_span_id",
        "session_id",
        "agent_id",
        "agent_name",
        "agent_role",
        "framework",
        "operation_type",
        "start_time",
        "end_time",
        "duration_ms",
        "input_tokens",
        "output_tokens",
        "model",
        "cost_usd",
        "input_payload",
        "output_payload",
        "status",
        "error_message",
        "otel_attributes",
    ]

    _EVAL_COLS = [
        "result_id",
        "span_id",
        "trace_id",
        "evaluation_type",
        "tier_used",
        "score",
        "confidence",
        "verdict",
        "details",
        "model_used",
        "latency_ms",
        "timestamp",
        "llm_call_made",
    ]

    def __init__(
        self,
        url: str | None = None,
        *,
        client: Any | None = None,  # noqa: ANN401
    ) -> None:
        self._url = (url if url is not None else os.getenv("PULSETRACE_CLICKHOUSE_URL", "")).strip()
        self._client = client
        self._schema_ensured = False

    def is_configured(self) -> bool:
        return bool(self._url) or self._client is not None

    def _get_client(self) -> Any:  # noqa: ANN401
        if self._client is not None:
            return self._client
        import clickhouse_connect

        host, port, database, username, password, secure = _parse_clickhouse_url(self._url)
        self._client = clickhouse_connect.get_client(
            host=host,
            port=port,
            database=database,
            username=username,
            password=password,
            secure=secure,
        )
        return self._client

    def ensure_schema(self) -> None:
        if self._schema_ensured:
            return
        client = self._get_client()
        client.command(
            """
            CREATE TABLE IF NOT EXISTS spans (
                span_id UUID,
                trace_id UUID,
                parent_span_id Nullable(UUID),
                session_id UUID,
                agent_id LowCardinality(String),
                agent_name String CODEC(ZSTD(1)),
                agent_role Nullable(String) CODEC(ZSTD(1)),
                framework LowCardinality(String),
                operation_type LowCardinality(String),
                start_time DateTime64(6),
                end_time Nullable(DateTime64(6)),
                duration_ms Nullable(Float64),
                input_tokens Nullable(Int32),
                output_tokens Nullable(Int32),
                model Nullable(String) CODEC(ZSTD(1)),
                cost_usd Nullable(Float64),
                input_payload String CODEC(ZSTD(1)),
                output_payload String CODEC(ZSTD(1)),
                status LowCardinality(String),
                error_message Nullable(String) CODEC(ZSTD(1)),
                otel_attributes String CODEC(ZSTD(1))
            ) ENGINE = MergeTree()
            ORDER BY (trace_id, start_time, span_id)
            """
        )
        client.command(
            """
            CREATE TABLE IF NOT EXISTS evaluation_results (
                result_id UUID,
                span_id UUID,
                trace_id UUID,
                evaluation_type LowCardinality(String),
                tier_used UInt8,
                score Float64,
                confidence Float64,
                verdict LowCardinality(String),
                details String CODEC(ZSTD(1)),
                model_used Nullable(String) CODEC(ZSTD(1)),
                latency_ms Float64,
                timestamp DateTime64(6),
                llm_call_made UInt8
            ) ENGINE = MergeTree()
            ORDER BY (trace_id, timestamp, result_id)
            """
        )
        self._schema_ensured = True

    def write_spans(self, spans: list[dict[str, Any]]) -> WriteResult:
        """Insert span dict rows (same shape as Timescale columns)."""
        if not self.is_configured():
            return WriteResult(rows_written=0)
        if not spans:
            return WriteResult(rows_written=0)
        self.ensure_schema()
        client = self._get_client()
        rows: list[list[Any]] = []
        for s in spans:
            rows.append(_span_row(s))
        client.insert("spans", rows, column_names=self._SPANS_COLS)
        return WriteResult(rows_written=len(spans))

    def write_evaluation_results(self, results: list[dict[str, Any]]) -> WriteResult:
        """Insert evaluation result dict rows."""
        if not self.is_configured():
            return WriteResult(rows_written=0)
        if not results:
            return WriteResult(rows_written=0)
        self.ensure_schema()
        client = self._get_client()
        rows = [_eval_row(r) for r in results]
        client.insert("evaluation_results", rows, column_names=self._EVAL_COLS)
        return WriteResult(rows_written=len(results))

    def query_spans(self, trace_id: str, limit: int = 1000) -> list[dict[str, Any]]:
        """Read spans for a trace (optional analytics path)."""
        if not self.is_configured():
            return []
        self.ensure_schema()
        client = self._get_client()
        result = client.query(
            """
            SELECT * FROM spans
            WHERE trace_id = {tid:UUID}
            ORDER BY start_time
            LIMIT {lim:UInt32}
            """,
            parameters={"tid": trace_id, "lim": int(limit)},
        )
        return [dict(zip(result.column_names, row, strict=False)) for row in result.result_rows]

    def query_evaluations(self, trace_id: str, limit: int = 2000) -> list[dict[str, Any]]:
        """Read evaluation_results for a trace."""
        if not self.is_configured():
            return []
        self.ensure_schema()
        client = self._get_client()
        result = client.query(
            """
            SELECT * FROM evaluation_results
            WHERE trace_id = {tid:UUID}
            ORDER BY timestamp
            LIMIT {lim:UInt32}
            """,
            parameters={"tid": trace_id, "lim": int(limit)},
        )
        return [dict(zip(result.column_names, row, strict=False)) for row in result.result_rows]


def _parse_clickhouse_url(url: str) -> tuple[str, int, str, str, str, bool]:
    """
    Parse clickhouse://host:port/db or https://user:pass@host:8443/db
    """
    if not url:
        return "localhost", 8123, "default", "default", "", False
    parsed = urlparse(url.replace("clickhouse://", "http://", 1))
    host = parsed.hostname or "localhost"
    port = parsed.port or (8443 if parsed.scheme == "https" else 8123)
    path = (parsed.path or "/").strip("/")
    database = path.split("/")[0] if path else "default"
    username = str(parsed.username or os.getenv("PULSETRACE_CLICKHOUSE_USER", "default"))
    password = str(parsed.password or os.getenv("PULSETRACE_CLICKHOUSE_PASSWORD", ""))
    secure = parsed.scheme == "https"
    return host, port, database, username, password, secure


def _json_str(v: Any) -> str:  # noqa: ANN401
    if v is None:
        return "{}"
    if isinstance(v, str):
        return v
    return json.dumps(v, default=str)


def _span_row(s: dict[str, Any]) -> list[Any]:
    from uuid import UUID

    def u(val: Any) -> Any:  # noqa: ANN401
        if val is None:
            return None
        if isinstance(val, UUID):
            return val
        return str(val)

    start = s.get("start_time")
    end = s.get("end_time")
    return [
        u(s.get("span_id")),
        u(s.get("trace_id")),
        u(s.get("parent_span_id")) if s.get("parent_span_id") else None,
        u(s.get("session_id")),
        str(s.get("agent_id", "")),
        str(s.get("agent_name", "")),
        s.get("agent_role"),
        str(s.get("framework", "")),
        str(s.get("operation_type", "")),
        start,
        end,
        s.get("duration_ms"),
        s.get("input_tokens"),
        s.get("output_tokens"),
        s.get("model"),
        float(s["cost_usd"]) if s.get("cost_usd") is not None else None,
        _json_str(s.get("input_payload")),
        _json_str(s.get("output_payload")),
        str(s.get("status", "ok")),
        s.get("error_message"),
        _json_str(s.get("otel_attributes") or {}),
    ]


def _eval_row(r: dict[str, Any]) -> list[Any]:
    from uuid import UUID

    def u(val: Any) -> Any:  # noqa: ANN401
        if val is None:
            return None
        if isinstance(val, UUID):
            return val
        return str(val)

    return [
        u(r.get("result_id")),
        u(r.get("span_id")),
        u(r.get("trace_id")),
        str(r.get("evaluation_type", "")),
        int(r.get("tier_used", 1)),
        float(r.get("score", 0.0)),
        float(r.get("confidence", 0.0)),
        str(r.get("verdict", "unknown")),
        _json_str(r.get("details") or {}),
        r.get("model_used"),
        float(r.get("latency_ms") or 0.0),
        r.get("timestamp"),
        1 if r.get("llm_call_made") else 0,
    ]
