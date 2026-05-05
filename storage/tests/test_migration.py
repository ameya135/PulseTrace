"""Unit tests for migration.py backfill (mocked DB; no live server required)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


def test_get_storage_mode_defaults_to_timescale(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PULSETRACE_STORAGE_MODE", raising=False)
    from storage.migration import get_storage_mode

    assert get_storage_mode() == "timescale"


def test_get_storage_mode_returns_env_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_STORAGE_MODE", "dual")
    from storage.migration import get_storage_mode

    assert get_storage_mode() == "dual"


def test_backfill_skipped_when_clickhouse_not_configured() -> None:
    from storage.clickhouse_adapter import ClickHouseAdapter
    from storage.migration import backfill_spans_to_clickhouse

    adapter = ClickHouseAdapter(url="")
    total = backfill_spans_to_clickhouse(adapter=adapter)
    assert total == 0


def test_backfill_writes_batches_to_clickhouse() -> None:
    from storage.clickhouse_adapter import ClickHouseAdapter, WriteResult
    from storage.migration import backfill_spans_to_clickhouse

    fake_spans = [
        {
            "span_id": "s1",
            "trace_id": "t1",
            "session_id": "se1",
            "agent_id": "a",
            "agent_name": "A",
            "framework": "langgraph",
            "operation_type": "llm_call",
            "start_time": "2026-01-01T00:00:00Z",
            "status": "ok",
            "otel_attributes": {},
        }
    ]

    mock_adapter = MagicMock(spec=ClickHouseAdapter)
    mock_adapter.is_configured.return_value = True
    mock_adapter.write_spans.return_value = WriteResult(rows_written=1)

    with patch(
        "storage.migration.iter_spans_from_timescale",
        return_value=iter([fake_spans]),
    ):
        total = backfill_spans_to_clickhouse(adapter=mock_adapter)

    assert total == 1
    mock_adapter.write_spans.assert_called_once_with(fake_spans)
