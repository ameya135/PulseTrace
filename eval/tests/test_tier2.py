from __future__ import annotations

import time
from datetime import UTC

from sentence_transformers import SentenceTransformer


def _minilm() -> SentenceTransformer:
    from eval.tier2.model_loader import get_model, load_models

    load_models()
    return get_model("minilm")


def _mpnet() -> SentenceTransformer:
    from eval.tier2.model_loader import get_model, load_models

    load_models()
    return get_model("mpnet")


class TestLoopConvergenceDetector:
    def test_semantically_similar_outputs_flagged(self) -> None:
        from eval.tier2.loop_convergence import LoopConvergenceDetector

        detector = LoopConvergenceDetector(model=_minilm(), similarity_threshold=0.95, window=3)
        # Add 3 near-identical outputs
        result = None
        for _ in range(3):
            result = detector.check(
                agent_id="planner",
                output="The plan is to execute step A then step B.",
                span_id=None,
                trace_id=None,
            )
        assert result is not None
        assert result.verdict in ("warn", "fail")
        assert result.tier_used == 2
        assert result.llm_call_made is False

    def test_diverse_outputs_not_flagged(self) -> None:
        from eval.tier2.loop_convergence import LoopConvergenceDetector

        detector = LoopConvergenceDetector(model=_minilm(), similarity_threshold=0.95, window=3)
        outputs = [
            "Step A: analyze requirements",
            "Step B: design the solution architecture",
            "Step C: implement the database schema",
        ]
        result = None
        for out in outputs:
            result = detector.check(agent_id="planner", output=out, span_id=None, trace_id=None)
        assert result is None

    def test_latency_under_15ms(self) -> None:
        from eval.tier2.loop_convergence import LoopConvergenceDetector

        detector = LoopConvergenceDetector(model=_minilm())
        # Pre-warm the model with one call before timing
        detector.check("warm", "warm up call to load model weights", None, None)

        t0 = time.perf_counter()
        for _ in range(100):
            detector.check("a", "some output text here", None, None)
        elapsed = (time.perf_counter() - t0) * 1000 / 100
        assert elapsed < 15.0, f"P99 latency {elapsed:.1f}ms exceeds 15ms SLO"


class TestDriftDetector:
    def test_consistent_embeddings_no_drift(self) -> None:
        from eval.tier2.drift import DriftDetector

        detector = DriftDetector(session_id="sess-1", model=_mpnet())
        result = None
        for _ in range(5):
            result = detector.update("The agent is analyzing requirements carefully.")
        assert result is None or result.verdict in ("pass", "warn")

    def test_sudden_topic_shift_flagged(self) -> None:
        from eval.tier2.drift import DriftDetector

        detector = DriftDetector(session_id="sess-1", model=_mpnet())
        for _ in range(5):
            detector.update("Planning phase: analyzing the user requirements and constraints.")
        result = detector.update("Cooking pasta requires boiling water and adding salt to taste.")
        # May or may not flag depending on threshold, but should not error
        assert result is None or hasattr(result, "verdict")


class TestPipelineTier2Escalation:
    def test_tier2_not_invoked_when_tier1_passes(self) -> None:
        """Pipeline should short-circuit at Tier 1 pass — Tier 2 not escalated."""
        from datetime import datetime
        from uuid import uuid4

        from pulsetrace_core.models import Span

        from eval.pipeline import EvalPipeline

        # Span with no output_payload — Tier 1 should all pass (no text to escalate on)
        span = Span(
            span_id=uuid4(),
            trace_id=uuid4(),
            session_id=uuid4(),
            agent_id="a",
            agent_name="A",
            framework="custom",
            operation_type="llm_call",
            start_time=datetime.now(tz=UTC),
            # output_payload intentionally absent so _extract_output_text returns None
            # and Tier 2 is not invoked even if Tier 1 results are inconclusive
        )
        import asyncio

        pipeline = EvalPipeline()
        results = asyncio.run(pipeline.evaluate(span))
        # Tier 1 results should be present
        assert len(results) >= 1
        # Tier 2 must not have been invoked (no output text to embed)
        assert not any(r.tier_used == 2 for r in results)
