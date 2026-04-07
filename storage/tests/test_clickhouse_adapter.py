"""Tests for ClickHouseAdapter (mocked client; no live server required)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from storage.clickhouse_adapter import ClickHouseAdapter, WriteResult


def _make_span_dict() -> dict:
    sid, tid, sess = uuid4(), uuid4(), uuid4()
    return {
        "span_id": sid,
        "trace_id": tid,
        "parent_span_id": None,
        "session_id": sess,
        "agent_id": "a1",
        "agent_name": "Agent",
        "agent_role": None,
        "framework": "langgraph",
        "operation_type": "llm_call",
        "start_time": datetime.now(tz=UTC),
        "end_time": None,
        "duration_ms": 1.0,
        "input_tokens": 10,
        "output_tokens": 5,
        "model": "gpt-4",
        "cost_usd": 0.01,
        "input_payload": {},
        "output_payload": {"text": "hi"},
        "status": "ok",
        "error_message": None,
        "otel_attributes": {},
    }


def _make_eval_dict() -> dict:
    return {
        "result_id": uuid4(),
        "span_id": uuid4(),
        "trace_id": uuid4(),
        "evaluation_type": "cost_anomaly",
        "tier_used": 1,
        "score": 0.9,
        "confidence": 0.95,
        "verdict": "pass",
        "details": {},
        "model_used": None,
        "latency_ms": 0.0,
        "timestamp": datetime.now(tz=UTC),
        "llm_call_made": False,
    }


class TestClickHouseAdapter:
    def test_adapter_connects_with_valid_url(self) -> None:
        adapter = ClickHouseAdapter(url="clickhouse://localhost:8123/pulsetrace")
        assert adapter.is_configured() is True

    def test_adapter_disabled_when_no_url(self) -> None:
        adapter = ClickHouseAdapter(url="")
        assert adapter.is_configured() is False

    def test_write_spans_batch(self) -> None:
        mock_client = MagicMock()
        adapter = ClickHouseAdapter(url="clickhouse://localhost:8123/pulsetrace", client=mock_client)
        adapter._schema_ensured = True  # skip DDL in test
        spans = [_make_span_dict() for _ in range(5)]
        result = adapter.write_spans(spans)
        assert isinstance(result, WriteResult)
        assert result.rows_written == 5
        mock_client.insert.assert_called_once()
        call_kw = mock_client.insert.call_args
        assert call_kw[0][0] == "spans"
        assert len(call_kw[0][1]) == 5

    def test_write_evaluation_results_batch(self) -> None:
        mock_client = MagicMock()
        adapter = ClickHouseAdapter(url="clickhouse://localhost:8123/pulsetrace", client=mock_client)
        adapter._schema_ensured = True
        results = [_make_eval_dict() for _ in range(3)]
        result = adapter.write_evaluation_results(results)
        assert result.rows_written == 3
        mock_client.insert.assert_called_once()
        assert mock_client.insert.call_args[0][0] == "evaluation_results"
