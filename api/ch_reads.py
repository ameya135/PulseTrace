"""Optional ClickHouse read path when ``PULSETRACE_STORAGE_MODE=clickhouse``."""

from __future__ import annotations

import json
import os
from typing import Any

from storage.clickhouse_adapter import ClickHouseAdapter


def use_clickhouse_for_analytics_reads() -> bool:
    """Use ClickHouse for span/evaluation list endpoints."""
    if os.getenv("PULSETRACE_READ_SPANS_FROM_CLICKHOUSE", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        return True
    return os.getenv("PULSETRACE_STORAGE_MODE", "timescale").strip().lower() == "clickhouse"


def clickhouse_reader() -> ClickHouseAdapter | None:
    ch = ClickHouseAdapter()
    return ch if ch.is_configured() else None


def normalize_span_row(r: dict[str, Any]) -> dict[str, Any]:
    out = dict(r)
    oa = out.get("otel_attributes")
    if isinstance(oa, str):
        try:
            out["otel_attributes"] = json.loads(oa) if oa else {}
        except json.JSONDecodeError:
            out["otel_attributes"] = {}
    for key in ("span_id", "trace_id", "parent_span_id", "session_id"):
        if key in out and out[key] is not None:
            out[key] = str(out[key])
    return out


def normalize_eval_row(r: dict[str, Any]) -> dict[str, Any]:
    out = dict(r)
    det = out.get("details")
    if isinstance(det, str):
        try:
            out["details"] = json.loads(det) if det else {}
        except json.JSONDecodeError:
            out["details"] = {}
    for key in ("result_id", "span_id", "trace_id"):
        if key in out and out[key] is not None:
            out[key] = str(out[key])
    return out
