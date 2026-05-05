"""Integration test: span with RAG payload produces rag_faithfulness EvaluationResult."""

from __future__ import annotations

import os

os.environ.setdefault("PULSETRACE_RAG_USE_EMBEDDINGS", "0")  # TF-IDF in CI
# TIER_MAX=1: sentence_transformers not installed in CI; RAG pipeline runs independently
# of the tier 1/2 loop-convergence models — it fires from _evaluate_rag() which is
# always called regardless of tier setting.
os.environ.setdefault("PULSETRACE_EVAL_TIER_MAX", "1")

from datetime import UTC, datetime  # noqa: E402
from uuid import uuid4  # noqa: E402

from pulsetrace_core.models import Span  # noqa: E402


def _rag_span() -> Span:
    return Span(
        span_id=uuid4(),
        trace_id=uuid4(),
        session_id=uuid4(),
        agent_id="rag-agent",
        agent_name="RAGAgent",
        framework="langgraph",
        operation_type="llm_call",
        start_time=datetime.now(tz=UTC),
        input_payload={
            "query": "What is the capital of France?",
        },
        output_payload={
            # _extract_output_text checks: text, content, output, message, result
            "content": "Paris is the capital of France.",
            "context_chunks": [
                "France is a country in Western Europe.",
                "Paris is the capital and most populous city of France.",
            ],
        },
    )


def test_rag_eval_fires_on_context_chunks() -> None:
    import asyncio

    from eval.pipeline import EvalPipeline

    pipeline = EvalPipeline()
    span = _rag_span()
    results = asyncio.run(pipeline.evaluate(span))
    rag_results = [r for r in results if r.evaluation_type == "rag_faithfulness"]
    assert (
        len(rag_results) == 1
    ), f"Expected 1 rag_faithfulness result, got: {[r.evaluation_type for r in results]}"
    r = rag_results[0]
    assert r.tier_used == 2
    assert 0.0 <= r.score <= 1.0
    assert r.verdict in ("pass", "warn", "fail")
    assert r.llm_call_made is False


def test_span_without_chunks_skips_rag() -> None:
    import asyncio

    from eval.pipeline import EvalPipeline

    pipeline = EvalPipeline()
    span = Span(
        span_id=uuid4(),
        trace_id=uuid4(),
        session_id=uuid4(),
        agent_id="planner",
        agent_name="Planner",
        framework="langgraph",
        operation_type="llm_call",
        start_time=datetime.now(tz=UTC),
        output_payload={"content": "Step 1: analyze the problem."},
    )
    results = asyncio.run(pipeline.evaluate(span))
    rag_results = [r for r in results if r.evaluation_type == "rag_faithfulness"]
    assert rag_results == [], "Should not produce RAG eval when no chunks present"


def test_rag_faithfulness_score_high_for_well_grounded_response() -> None:
    from eval.rag.pipeline import RAGFaithfulnessPipeline

    pipe = RAGFaithfulnessPipeline()
    result = pipe.run(
        query="capital of France?",
        chunks=["Paris is the capital of France.", "France is in Europe."],
        response="Paris is the capital of France.",
        context="Paris is the capital of France. France is in Europe.",
    )
    assert result.aggregate_score >= 0.5
    assert result.claims.supported_ratio >= 0.5


def test_rag_faithfulness_score_low_for_hallucinated_response() -> None:
    from eval.rag.pipeline import RAGFaithfulnessPipeline

    pipe = RAGFaithfulnessPipeline()
    result = pipe.run(
        query="capital of France?",
        chunks=["France is a country in Europe."],
        response="Berlin is the capital of France and was founded by Emperor Augustus.",
        context="France is a country in Europe.",
    )
    assert result.aggregate_score < 0.75
