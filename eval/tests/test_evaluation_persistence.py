from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pulsetrace_core.models import EvaluationResult


@pytest.mark.asyncio
async def test_persist_evaluation_result_inserts_row_and_commits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from eval import alert_utils

    executed: list[tuple[Any, dict[str, Any]]] = []

    class FakeSession:
        async def __aenter__(self) -> FakeSession:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def execute(self, query: Any, params: dict[str, Any]) -> None:
            executed.append((query, params))

        commit = AsyncMock()

    fake_session = FakeSession()
    monkeypatch.setattr(alert_utils, "AsyncSessionLocal", lambda: fake_session)

    result = EvaluationResult(
        result_id=uuid4(),
        span_id=uuid4(),
        trace_id=uuid4(),
        evaluation_type="quality_regression",
        tier_used=4,
        score=0.42,
        confidence=0.91,
        verdict="warn",
        details={"reason": "drift"},
        model_used="local",
        latency_ms=12.5,
        timestamp=datetime.now(tz=UTC),
        llm_call_made=False,
    )

    await alert_utils.persist_evaluation_result(result)

    assert len(executed) == 1
    params = executed[0][1]
    assert params["result_id"] == result.result_id
    assert params["span_id"] == result.span_id
    assert params["trace_id"] == result.trace_id
    assert params["evaluation_type"] == "quality_regression"
    assert params["tier_used"] == 4
    assert params["llm_call_made"] is False
    fake_session.commit.assert_awaited_once()
