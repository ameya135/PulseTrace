from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest


def test_tier4_disabled_when_no_key_set() -> None:
    os.environ.pop("PULSETRACE_EVAL_LLM_FALLBACK_KEY", None)
    os.environ.pop("PULSETRACE_EVAL_TIER_MAX", None)
    import importlib

    import eval.tier4.llm_fallback as mod

    importlib.reload(mod)
    dispatcher = mod.LLMFallbackDispatcher()
    assert dispatcher.is_enabled() is False


def test_tier4_disabled_when_key_set_but_tier_max_too_low(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "2")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    assert dispatcher.is_enabled() is False


def test_tier4_enabled_when_key_and_tier_max_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "4")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    assert dispatcher.is_enabled() is True


def test_tier4_task_whitelist() -> None:
    from eval.tier4.llm_fallback import TIER4_TASK_WHITELIST

    assert "open_ended_quality" in TIER4_TASK_WHITELIST
    assert "rubric_scoring" in TIER4_TASK_WHITELIST
    assert "mathematical_facts" in TIER4_TASK_WHITELIST
    assert "complex_reasoning" in TIER4_TASK_WHITELIST


def test_tier4_dispatch_returns_none_when_disabled() -> None:
    os.environ.pop("PULSETRACE_EVAL_LLM_FALLBACK_KEY", None)
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    result = asyncio.run(dispatcher.dispatch("open_ended_quality", {"text": "hello"}))
    assert result is None


def test_tier4_dispatch_returns_none_for_unlisted_task(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "4")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    result = asyncio.run(dispatcher.dispatch("schema_validation", {"text": "hello"}))
    assert result is None


def test_tier4_dispatch_returns_parsed_result_for_whitelisted_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "4")
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_PROVIDER", "openai")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": (
                        '{"verdict": "pass", "score": 0.9, '
                        '"confidence": 0.85, "reasoning": "Looks good."}'
                    ),
                }
            }
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
    }
    mock_response.raise_for_status = MagicMock()

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=mock_response)

    with patch("eval.tier4.llm_fallback.httpx.AsyncClient", return_value=mock_client):
        result = asyncio.run(dispatcher.dispatch("open_ended_quality", {"text": "hello world"}))

    assert result is not None
    assert result["verdict"] == "pass"
    assert result["score"] == 0.9
    assert result["confidence"] == 0.85
    assert result["reasoning"] == "Looks good."
    assert "latency_ms" in result
    assert "model" in result


def test_tier4_dispatch_returns_none_on_api_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "4")
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_PROVIDER", "openai")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(side_effect=Exception("connection timeout"))

    with patch("eval.tier4.llm_fallback.httpx.AsyncClient", return_value=mock_client):
        result = asyncio.run(dispatcher.dispatch("open_ended_quality", {"text": "hello world"}))

    assert result is None


def test_tier4_dispatch_anthropic_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-ant-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "4")
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_PROVIDER", "anthropic")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    assert dispatcher._provider == "anthropic"
    assert "claude" in dispatcher._model

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "content": [
            {
                "text": (
                    '{"verdict": "warn", "score": 0.6, '
                    '"confidence": 0.7, "reasoning": "Borderline."}'
                ),
            }
        ],
        "usage": {"input_tokens": 80, "output_tokens": 30},
    }
    mock_response.raise_for_status = MagicMock()

    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=mock_response)

    with patch("eval.tier4.llm_fallback.httpx.AsyncClient", return_value=mock_client):
        result = asyncio.run(dispatcher.dispatch("complex_reasoning", {"query": "solve x^2+1=0"}))

    assert result is not None
    assert result["verdict"] == "warn"
    assert result["provider"] == "anthropic"


class TestTier4CostTracker:
    def test_record_and_get_summary(self) -> None:
        from eval.tier4.cost_tracker import Tier4CostTracker

        tracker = Tier4CostTracker()
        tracker.record("openai", "gpt-4o-mini", 100, 50, 0.0001)
        tracker.record("openai", "gpt-4o-mini", 200, 100, 0.0002)
        tracker.record("anthropic", "claude-3-5-haiku-20241022", 150, 75, 0.0003)

        summary = tracker.get_summary()
        assert summary["total_calls"] == 3
        assert abs(summary["total_cost_usd"] - 0.0006) < 1e-9
        assert summary["total_input_tokens"] == 450
        assert summary["total_output_tokens"] == 225
        assert "openai" in summary["by_provider"]
        assert "anthropic" in summary["by_provider"]
        assert summary["by_provider"]["openai"]["calls"] == 2
        assert summary["by_provider"]["anthropic"]["calls"] == 1

    def test_get_daily_usage(self) -> None:
        from eval.tier4.cost_tracker import Tier4CostTracker

        tracker = Tier4CostTracker()
        tracker.record("openai", "gpt-4o-mini", 100, 50, 0.0001)
        tracker.record("anthropic", "claude-3-5-haiku-20241022", 200, 100, 0.0002)

        daily = tracker.get_daily_usage()
        assert len(daily) >= 1
        first_day = daily[0]
        assert "date" in first_day
        assert first_day["calls"] >= 2

    def test_empty_summary(self) -> None:
        from eval.tier4.cost_tracker import Tier4CostTracker

        tracker = Tier4CostTracker()
        summary = tracker.get_summary()
        assert summary["total_calls"] == 0
        assert summary["total_cost_usd"] == 0.0

    def test_singleton(self) -> None:
        from eval.tier4.cost_tracker import Tier4CostTracker

        a = Tier4CostTracker.get_instance()
        b = Tier4CostTracker.get_instance()
        assert a is b


def _build_mock_pipeline(tier4_enabled: bool = False) -> object:
    import sys
    import threading

    sys.modules.setdefault("sentence_transformers", MagicMock())
    sys.modules.setdefault("transformers", MagicMock())

    from eval.pipeline import EvalPipeline

    pipeline = EvalPipeline.__new__(EvalPipeline)
    from eval.tier1.isolation_forest import IsolationForestEvaluator
    from eval.tier1.schema_validator import SchemaValidator
    from eval.tier1.token_stats import TokenStatsEvaluator

    pipeline._schema_validator = SchemaValidator()
    pipeline._token_stats = TokenStatsEvaluator()
    pipeline._isolation_forest = IsolationForestEvaluator()
    pipeline._tier2_enabled = True
    pipeline._tier3_enabled = tier4_enabled
    pipeline._tier4_enabled = tier4_enabled
    pipeline._mpnet_model = None
    pipeline._drift_detectors = {}
    pipeline._drift_lock = threading.Lock()

    from eval.tier2.loop_convergence import LoopConvergenceDetector
    from eval.tier2.model_loader import get_model, load_models

    load_models()
    pipeline._loop_detector = LoopConvergenceDetector(model=get_model("minilm"))

    if tier4_enabled:
        from eval.tier4.llm_fallback import LLMFallbackDispatcher

        pipeline._tier4_dispatcher = LLMFallbackDispatcher()

    return pipeline


class TestPipelineTier4Escalation:
    def test_tier4_not_invoked_when_tier_max_below_4(self) -> None:
        with patch.dict(os.environ, {"PULSETRACE_EVAL_TIER_MAX": "2"}):
            pipeline = _build_mock_pipeline(tier4_enabled=False)
            from pulsetrace_core.models import Span

            span = Span(
                span_id=uuid4(),
                trace_id=uuid4(),
                session_id=uuid4(),
                agent_id="agent-1",
                agent_name="Agent 1",
                framework="langgraph",
                operation_type="llm_call",
                start_time=datetime.now(tz=UTC),
                output_payload={"text": "some output"},
            )
            import asyncio

            results = asyncio.run(pipeline.evaluate(span))
            assert not any(r.tier_used == 4 for r in results)

    def test_tier4_invoked_when_tier3_inconclusive(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
        monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "4")
        monkeypatch.setenv("PULSETRACE_EVAL_LLM_PROVIDER", "openai")

        pipeline = _build_mock_pipeline(tier4_enabled=True)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": '{"verdict": "pass", "score": 0.95, '
                        '"confidence": 0.9, "reasoning": "LLM says pass"}',
                    }
                }
            ],
            "usage": {"prompt_tokens": 50, "completion_tokens": 20},
        }
        mock_response.raise_for_status = MagicMock()

        mock_client = MagicMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_response)

        from pulsetrace_core.models import EvaluationResult, Span

        EvaluationResult(
            result_id=uuid4(),
            span_id=uuid4(),
            trace_id=uuid4(),
            evaluation_type="faithfulness",
            tier_used=3,
            score=0.4,
            confidence=0.4,
            verdict="unknown",
            details={},
            model_used="test-nli",
            latency_ms=1.0,
            timestamp=datetime.now(tz=UTC),
            llm_call_made=False,
        )

        pipeline._tier4_dispatcher._tier_max = 4  # noqa: SLF001
        pipeline._tier4_dispatcher._api_key = "sk-test-123"  # noqa: SLF001

        async def _run_eval() -> list:
            span = Span(
                span_id=uuid4(),
                trace_id=uuid4(),
                session_id=uuid4(),
                agent_id="agent-1",
                agent_name="Agent 1",
                framework="langgraph",
                operation_type="llm_call",
                start_time=datetime.now(tz=UTC),
                output_payload={"text": "some output text"},
            )
            return await pipeline.evaluate(span)

        with patch("eval.tier4.llm_fallback.httpx.AsyncClient", return_value=mock_client):
            results = asyncio.run(_run_eval())

        tier4_results = [r for r in results if r.tier_used == 4]
        assert len(tier4_results) >= 1
