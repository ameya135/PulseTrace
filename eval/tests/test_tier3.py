from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

sys.modules.setdefault("sentence_transformers", MagicMock())  # noqa: E402
sys.modules.setdefault("transformers", MagicMock())  # noqa: E402

from pulsetrace_core.models import Span  # noqa: E402


def make_span(**kwargs: object) -> Span:
    defaults: dict[str, object] = {
        "span_id": uuid4(),
        "trace_id": uuid4(),
        "session_id": uuid4(),
        "agent_id": "agent-1",
        "agent_name": "Agent 1",
        "framework": "langgraph",
        "operation_type": "llm_call",
        "start_time": datetime.now(tz=UTC),
    }
    defaults.update(kwargs)
    return Span(**defaults)


class TestEntailmentEvaluator:
    def test_entailment_pair_returns_correct_structure(self) -> None:
        from eval.tier3.entailment import EntailmentEvaluator

        mock_pipe = MagicMock()
        mock_pipe.return_value = [
            [
                {"label": "ENTAILMENT", "score": 0.98},
                {"label": "NEUTRAL", "score": 0.01},
                {"label": "CONTRADICTION", "score": 0.01},
            ]
        ]
        evaluator = EntailmentEvaluator(pipeline=mock_pipe)
        result = evaluator.evaluate_pair(
            premise="The cat sat on the mat.",
            hypothesis="The cat was sitting.",
        )
        assert result["label"] == "entailment"
        assert 0.0 <= result["score"] <= 1.0
        assert "latency_ms" in result

    def test_contradiction_pair(self) -> None:
        from eval.tier3.entailment import EntailmentEvaluator

        mock_pipe = MagicMock()
        mock_pipe.return_value = [
            [
                {"label": "CONTRADICTION", "score": 0.92},
                {"label": "NEUTRAL", "score": 0.05},
                {"label": "ENTAILMENT", "score": 0.03},
            ]
        ]
        evaluator = EntailmentEvaluator(pipeline=mock_pipe)
        result = evaluator.evaluate_pair(
            premise="The cat sat on the mat.",
            hypothesis="The dog was running outside.",
        )
        assert result["label"] == "contradiction"

    def test_evaluate_returns_evaluation_result(self) -> None:
        from eval.tier3.entailment import EntailmentEvaluator

        mock_pipe = MagicMock()
        mock_pipe.return_value = [
            [
                {"label": "ENTAILMENT", "score": 0.95},
            ]
        ]
        evaluator = EntailmentEvaluator(pipeline=mock_pipe)
        span = make_span(
            input_payload={"text": "The cat sat on the mat."},
            output_payload={"text": "The cat was sitting."},
        )
        result = evaluator.evaluate(span)
        assert result is not None
        assert result.tier_used == 3
        assert result.evaluation_type == "faithfulness"
        assert result.verdict == "pass"
        assert result.llm_call_made is False
        assert result.model_used is not None

    def test_evaluate_returns_none_when_no_input(self) -> None:
        from eval.tier3.entailment import EntailmentEvaluator

        evaluator = EntailmentEvaluator(pipeline=MagicMock())
        span = make_span(output_payload={"text": "some output"})
        result = evaluator.evaluate(span)
        assert result is None

    def test_evaluate_returns_none_when_no_output(self) -> None:
        from eval.tier3.entailment import EntailmentEvaluator

        evaluator = EntailmentEvaluator(pipeline=MagicMock())
        span = make_span(input_payload={"text": "some input"})
        result = evaluator.evaluate(span)
        assert result is None


class TestFaithfulnessEvaluator:
    def test_supported_claim(self) -> None:
        from eval.tier3.faithfulness import FaithfulnessEvaluator

        mock_pipe = MagicMock()
        mock_pipe.return_value = [{"generated_text": "yes"}]
        evaluator = FaithfulnessEvaluator(pipeline=mock_pipe)
        result = evaluator.evaluate_claim(
            claim="Paris is the capital of France.",
            document="France is a country in Europe. Its capital city is Paris.",
        )
        assert result["label"] == "supported"
        assert result["score"] > 0.0

    def test_unsupported_claim(self) -> None:
        from eval.tier3.faithfulness import FaithfulnessEvaluator

        mock_pipe = MagicMock()
        mock_pipe.return_value = [{"generated_text": "no"}]
        evaluator = FaithfulnessEvaluator(pipeline=mock_pipe)
        result = evaluator.evaluate_claim(
            claim="Berlin is the capital of France.",
            document="France is a country in Europe. Its capital city is Paris.",
        )
        assert result["label"] == "unsupported"

    def test_evaluate_returns_evaluation_result(self) -> None:
        from eval.tier3.faithfulness import FaithfulnessEvaluator

        mock_pipe = MagicMock()
        mock_pipe.return_value = [{"generated_text": "yes"}]
        evaluator = FaithfulnessEvaluator(pipeline=mock_pipe)
        span = make_span(
            input_payload={"text": "France is a country. Its capital is Paris."},
            output_payload={"text": "Paris is the capital of France."},
        )
        result = evaluator.evaluate(span)
        assert result is not None
        assert result.tier_used == 3
        assert result.evaluation_type == "faithfulness"
        assert result.verdict == "pass"
        assert result.llm_call_made is False

    def test_evaluate_returns_none_when_no_input(self) -> None:
        from eval.tier3.faithfulness import FaithfulnessEvaluator

        evaluator = FaithfulnessEvaluator(pipeline=MagicMock())
        span = make_span(output_payload={"text": "some output"})
        result = evaluator.evaluate(span)
        assert result is None


class TestTier3ModelLoader:
    def test_load_and_get_pipeline(self) -> None:
        from eval.tier3.model_loader import _pipeline_cache, get_pipeline, load_tier3_models

        mock_nli = MagicMock()
        mock_mc = MagicMock()
        transformers_mock = sys.modules["transformers"]
        transformers_mock.pipeline = MagicMock(side_effect=[mock_nli, mock_mc])

        _pipeline_cache.clear()
        load_tier3_models()
        assert "nli" in _pipeline_cache
        assert "minicheck" in _pipeline_cache
        assert get_pipeline("nli") is mock_nli
        assert get_pipeline("minicheck") is mock_mc
        _pipeline_cache.clear()

    def test_get_pipeline_raises_on_missing(self) -> None:
        from eval.tier3.model_loader import _pipeline_cache, get_pipeline

        _pipeline_cache.clear()
        with pytest.raises(RuntimeError, match="not loaded"):
            get_pipeline("nonexistent")


def _build_mock_pipeline(tier3_enabled: bool = False) -> object:
    from eval.pipeline import EvalPipeline

    pipeline = EvalPipeline.__new__(EvalPipeline)
    from eval.tier1.isolation_forest import IsolationForestEvaluator
    from eval.tier1.schema_validator import SchemaValidator
    from eval.tier1.token_stats import TokenStatsEvaluator

    pipeline._schema_validator = SchemaValidator()
    pipeline._token_stats = TokenStatsEvaluator()
    pipeline._isolation_forest = IsolationForestEvaluator()
    pipeline._tier2_enabled = True
    pipeline._tier3_enabled = tier3_enabled
    pipeline._mpnet_model = None
    pipeline._drift_detectors = {}
    import threading

    pipeline._drift_lock = threading.Lock()

    from eval.tier2.loop_convergence import LoopConvergenceDetector
    from eval.tier2.model_loader import get_model, load_models

    load_models()
    pipeline._loop_detector = LoopConvergenceDetector(model=get_model("minilm"))

    if tier3_enabled:
        from eval.tier3.entailment import EntailmentEvaluator
        from eval.tier3.faithfulness import FaithfulnessEvaluator

        mock_nli_pipe = MagicMock()
        mock_minicheck_pipe = MagicMock()
        pipeline._entailment_evaluator = EntailmentEvaluator(pipeline=mock_nli_pipe)
        pipeline._faithfulness_evaluator = FaithfulnessEvaluator(pipeline=mock_minicheck_pipe)
        pipeline._mock_nli_pipe = mock_nli_pipe
        pipeline._mock_minicheck_pipe = mock_minicheck_pipe

    return pipeline


class TestPipelineTier3Escalation:
    def test_tier3_not_invoked_when_tier_max_below_3(self) -> None:
        with patch.dict(os.environ, {"PULSETRACE_EVAL_TIER_MAX": "2"}):
            pipeline = _build_mock_pipeline(tier3_enabled=False)
            span = make_span(
                input_payload={"text": "test input"},
                output_payload={"text": "test output"},
            )
            import asyncio

            results = asyncio.run(pipeline.evaluate(span))
            assert not any(r.tier_used == 3 for r in results)

    def test_tier3_invoked_when_tier2_inconclusive(self) -> None:
        from unittest.mock import patch

        from pulsetrace_core.models import EvaluationResult

        with patch.dict(os.environ, {"PULSETRACE_EVAL_TIER_MAX": "3"}):
            pipeline = _build_mock_pipeline(tier3_enabled=True)

        mock_nli_pipe = pipeline._mock_nli_pipe
        mock_nli_pipe.return_value = [[{"label": "ENTAILMENT", "score": 0.95}]]

        tier2_low_conf = EvaluationResult(
            result_id=uuid4(),
            span_id=uuid4(),
            trace_id=uuid4(),
            evaluation_type="loop_convergence",
            tier_used=2,
            score=0.5,
            confidence=0.5,
            verdict="unknown",
            details={},
            model_used="test",
            latency_ms=1.0,
            timestamp=datetime.now(tz=UTC),
            llm_call_made=False,
        )
        pipeline._loop_detector.check = MagicMock(return_value=tier2_low_conf)

        span = make_span(
            input_payload={"text": "The cat sat on the mat."},
            output_payload={"text": "The cat was sitting on the mat."},
        )
        import asyncio

        results = asyncio.run(pipeline.evaluate(span))
        tier3_results = [r for r in results if r.tier_used == 3]
        assert len(tier3_results) >= 1

    def test_tier3_only_fires_for_tier2_inconclusive(self) -> None:
        from unittest.mock import patch

        with patch.dict(os.environ, {"PULSETRACE_EVAL_TIER_MAX": "3"}):
            pipeline = _build_mock_pipeline(tier3_enabled=True)

        mock_nli_pipe = pipeline._mock_nli_pipe
        mock_minicheck_pipe = pipeline._mock_minicheck_pipe

        span = make_span()
        import asyncio

        results = asyncio.run(pipeline.evaluate(span))
        tier3_results = [r for r in results if r.tier_used == 3]
        assert len(tier3_results) == 0
        mock_nli_pipe.assert_not_called()
        mock_minicheck_pipe.assert_not_called()
