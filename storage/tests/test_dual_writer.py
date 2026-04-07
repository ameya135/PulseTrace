"""Tests for DualWriter."""

from __future__ import annotations

from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from storage.clickhouse_adapter import ClickHouseAdapter, WriteResult
from storage.dual_writer import DualWriter


def _span() -> dict:
    return {
        "span_id": str(uuid4()),
        "trace_id": str(uuid4()),
        "session_id": str(uuid4()),
        "agent_id": "a",
        "agent_name": "A",
        "framework": "langgraph",
        "operation_type": "llm_call",
        "start_time": "2026-01-01T00:00:00Z",
        "status": "ok",
        "otel_attributes": {},
    }


@pytest.mark.asyncio
async def test_writes_to_both_backends() -> None:
    primary_calls: list[list] = []

    async def primary(spans: list) -> None:
        primary_calls.append(spans)

    ch = MagicMock(spec=ClickHouseAdapter)
    ch.is_configured.return_value = True
    ch.write_spans.return_value = WriteResult(rows_written=2)

    dw = DualWriter(clickhouse=ch, primary_write_spans=primary)
    status = await dw.write_spans([_span(), _span()])
    assert len(primary_calls) == 1
    assert len(primary_calls[0]) == 2
    assert status.timescale_ok is True
    assert status.clickhouse_ok is True
    assert status.clickhouse_rows == 2
    ch.write_spans.assert_called_once()


@pytest.mark.asyncio
async def test_continues_on_clickhouse_failure() -> None:
    async def primary(spans: list) -> None:
        pass

    ch = MagicMock(spec=ClickHouseAdapter)
    ch.is_configured.return_value = True
    ch.write_spans.side_effect = RuntimeError("CH down")

    dw = DualWriter(clickhouse=ch, primary_write_spans=primary)
    status = await dw.write_spans([_span()])
    assert status.timescale_ok is True
    assert status.clickhouse_ok is False
    assert status.clickhouse_error is not None


@pytest.mark.asyncio
async def test_reports_write_status_per_backend() -> None:
    async def primary(spans: list) -> None:
        pass

    ch = MagicMock(spec=ClickHouseAdapter)
    ch.is_configured.return_value = True
    ch.write_spans.return_value = WriteResult(rows_written=1)

    dw = DualWriter(clickhouse=ch, primary_write_spans=primary)
    status = await dw.write_spans([_span()])
    assert status.clickhouse_rows == 1


@pytest.mark.asyncio
async def test_writes_evaluation_results_to_primary_and_clickhouse() -> None:
    primary_eval_calls: list[list] = []

    async def primary_eval(rows: list) -> None:
        primary_eval_calls.append(rows)

    ch = MagicMock(spec=ClickHouseAdapter)
    ch.is_configured.return_value = True
    ch.write_evaluation_results.return_value = WriteResult(rows_written=1)

    er = {
        "result_id": str(uuid4()),
        "span_id": str(uuid4()),
        "trace_id": str(uuid4()),
        "evaluation_type": "cost_anomaly",
        "tier_used": 1,
        "score": 1.0,
        "confidence": 1.0,
        "verdict": "pass",
        "timestamp": "2026-01-01T00:00:00Z",
    }

    dw = DualWriter(
        clickhouse=ch,
        primary_write_evaluations=primary_eval,
    )
    status = await dw.write_evaluation_results([er])
    assert len(primary_eval_calls) == 1
    assert primary_eval_calls[0][0]["evaluation_type"] == "cost_anomaly"
    assert status.timescale_ok is True
    assert status.clickhouse_ok is True
    assert status.clickhouse_rows == 1
    ch.write_evaluation_results.assert_called_once()
