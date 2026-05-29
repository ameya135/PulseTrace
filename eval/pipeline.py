from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pulsetrace_core.models import EvaluationResult, Span

    from eval.rag.pipeline import RAGFaithfulnessPipeline
    from eval.tier2.drift import DriftDetector

logger = logging.getLogger(__name__)

_MAX_DRIFT_SESSIONS = 500

_TIER4_EVAL_TYPES: dict[str, str] = {
    "open_ended_quality": "quality_regression",
    "rubric_scoring": "quality_regression",
    "mathematical_facts": "quality_regression",
    "complex_reasoning": "quality_regression",
}


def _extract_output_text(span: Span) -> str | None:
    """
    Extract a plain-text string from the span's output_payload dict.
    Looks for common keys ('text', 'content', 'output', 'message') before
    falling back to a string representation of the whole dict.
    Returns None if output_payload is absent.
    """
    payload = span.output_payload
    if payload is None:
        return None
    for key in ("text", "content", "output", "message", "result"):
        value = payload.get(key)
        if isinstance(value, str):
            return value
    # Last resort: join all string values so convergence detection still works
    parts = [v for v in payload.values() if isinstance(v, str)]
    return " ".join(parts) if parts else None


class EvalPipeline:
    """
    Tier orchestrator.
    - Tier 1: always runs (deterministic, <1ms)
    - Tier 2: runs when Tier 1 is inconclusive (verdict=unknown or confidence<0.8),
              unless PULSETRACE_EVAL_TIER_MAX=1
    - Tier 3: runs when Tier 2 is inconclusive AND PULSETRACE_EVAL_TIER_MAX>=3
    """

    def __init__(self) -> None:
        from eval.tier1.isolation_forest import IsolationForestEvaluator
        from eval.tier1.schema_validator import SchemaValidator
        from eval.tier1.token_stats import TokenStatsEvaluator

        tier_max = int(os.getenv("PULSETRACE_EVAL_TIER_MAX", "2"))
        self._schema_validator = SchemaValidator()
        self._token_stats = TokenStatsEvaluator()
        self._isolation_forest = IsolationForestEvaluator()
        self._tier2_enabled = tier_max >= 2
        self._tier3_enabled = tier_max >= 3
        self._tier4_enabled = tier_max >= 4

        self._drift_detectors: OrderedDict[str, DriftDetector] = OrderedDict()
        self._drift_lock = threading.Lock()

        if self._tier2_enabled:
            from eval.tier2.loop_convergence import LoopConvergenceDetector
            from eval.tier2.model_loader import get_model, load_models

            load_models()
            self._loop_detector = LoopConvergenceDetector(model=get_model("minilm"))
            self._mpnet_model = get_model("mpnet") if tier_max >= 2 else None

        if self._tier3_enabled:
            from eval.tier3.entailment import EntailmentEvaluator
            from eval.tier3.faithfulness import FaithfulnessEvaluator
            from eval.tier3.model_loader import load_tier3_models

            load_tier3_models()
            self._entailment_evaluator = EntailmentEvaluator()
            self._faithfulness_evaluator = FaithfulnessEvaluator()

        if self._tier4_enabled:
            from eval.tier4.llm_fallback import LLMFallbackDispatcher

            self._tier4_dispatcher = LLMFallbackDispatcher()

        self._rag_pipeline: RAGFaithfulnessPipeline | None = None

    def _evaluate_rag(self, span: Span, output_text: str | None) -> EvaluationResult | None:
        """When payloads include retrieved chunks, run RAG faithfulness (BM25 + claims + NER)."""
        if output_text is None:
            return None
        out = span.output_payload or {}
        inp = span.input_payload or {}
        chunks = (
            out.get("context_chunks")
            or out.get("retrieved_documents")
            or inp.get("context_chunks")
            or inp.get("retrieved_documents")
        )
        if not chunks:
            return None
        if isinstance(chunks, str):
            chunks = [chunks]
        query = str(inp.get("query") or inp.get("user_query") or out.get("query") or "")
        context_blob = "\n\n".join(str(c) for c in chunks)

        from datetime import UTC, datetime
        from uuid import uuid4

        from pulsetrace_core.models import EvaluationResult

        from eval.rag.pipeline import RAGFaithfulnessPipeline

        if self._rag_pipeline is None:
            self._rag_pipeline = RAGFaithfulnessPipeline()
        r = self._rag_pipeline.run(
            query=query,
            chunks=list(chunks),
            response=output_text,
            context=context_blob,
        )
        agg = r.aggregate_score
        if agg >= 0.7:
            verdict: str = "pass"
        elif agg >= 0.4:
            verdict = "warn"
        else:
            verdict = "fail"
        return EvaluationResult(
            result_id=uuid4(),
            span_id=span.span_id,
            trace_id=span.trace_id,
            evaluation_type="rag_faithfulness",
            tier_used=2,
            score=min(1.0, max(0.0, agg)),
            confidence=0.85,
            verdict=verdict,  # type: ignore[arg-type]
            details={
                "bm25_scores": r.bm25_scores,
                "chunk_cosine_scores": r.chunk_cosine_scores,
                "supported_claim_ratio": r.claims.supported_ratio,
                "hallucinated_entities": r.entities.hallucinated_entities,
                "aggregate_score": r.aggregate_score,
            },
            model_used="rag_pipeline",
            latency_ms=0.0,
            timestamp=datetime.now(tz=UTC),
            llm_call_made=False,
        )

    def _get_drift_detector(self, session_id: str) -> DriftDetector:
        """Get or create a DriftDetector for the given session_id (LRU-bounded)."""
        from eval.tier2.drift import DriftDetector

        with self._drift_lock:
            if session_id not in self._drift_detectors:
                if len(self._drift_detectors) >= _MAX_DRIFT_SESSIONS:
                    self._drift_detectors.popitem(last=False)  # evict oldest
                self._drift_detectors[session_id] = DriftDetector(
                    session_id=session_id,
                    model=self._mpnet_model,
                )
            self._drift_detectors.move_to_end(session_id)
            return self._drift_detectors[session_id]

    async def evaluate(self, span: Span) -> list[EvaluationResult]:
        """Run Tier 1. Escalate to Tier 2 for inconclusive results. Tier 4 is async."""
        results: list[EvaluationResult] = []

        # Schema validation
        schema_result = self._schema_validator.evaluate(span)
        results.append(schema_result)

        # Token stats
        token_result = self._token_stats.evaluate(span)
        results.append(token_result)

        # Isolation forest (evaluate before training on this point to avoid leakage)
        forest_result = self._isolation_forest.evaluate(span)
        results.append(forest_result)
        self._isolation_forest.fit_one(
            {
                "cost": float(span.cost_usd or 0.0),
                "tokens": float((span.input_tokens or 0) + (span.output_tokens or 0)),
                "duration": float(span.duration_ms or 0.0),
            }
        )

        output_text = _extract_output_text(span)

        rag_eval = self._evaluate_rag(span, output_text)
        if rag_eval is not None:
            results.append(rag_eval)

        # Tier 2 escalation: check if any Tier 1 result is inconclusive
        if self._tier2_enabled:
            inconclusive = any(r.verdict == "unknown" or r.confidence < 0.8 for r in results)
            if inconclusive and output_text is not None:
                tier2_result = self._loop_detector.check(
                    agent_id=span.agent_id,
                    output=output_text,
                    span_id=span.span_id,
                    trace_id=span.trace_id,
                )
                if tier2_result is not None:
                    results.append(tier2_result)

                # DriftDetector: per-session, using mpnet
                if self._mpnet_model is not None:
                    session_id = str(span.session_id)
                    drift_detector = self._get_drift_detector(session_id)
                    drift_result = drift_detector.update(
                        output_text,
                        span_id=span.span_id,
                        trace_id=span.trace_id,
                    )
                    if drift_result is not None:
                        results.append(drift_result)

        if self._tier3_enabled:
            tier2_inconclusive = any(
                r.tier_used == 2 and (r.verdict == "unknown" or r.confidence < 0.7) for r in results
            )
            if tier2_inconclusive and output_text is not None:
                entailment_result = self._entailment_evaluator.evaluate(span)
                if entailment_result is not None:
                    results.append(entailment_result)
                faithfulness_result = self._faithfulness_evaluator.evaluate(span)
                if faithfulness_result is not None:
                    results.append(faithfulness_result)

        if getattr(self, "_tier4_enabled", False):
            tier3_inconclusive = any(
                r.tier_used == 3 and (r.verdict == "unknown" or r.confidence <= 0.7)
                for r in results
            )
            tier3_absent_with_inconclusive = not any(r.tier_used == 3 for r in results) and any(
                r.tier_used <= 2 and (r.verdict == "unknown" or r.confidence <= 0.7)
                for r in results
            )
            should_invoke_tier4 = (
                tier3_inconclusive or tier3_absent_with_inconclusive
            ) and output_text is not None
            if should_invoke_tier4:
                from datetime import UTC, datetime
                from uuid import uuid4

                from pulsetrace_core.models import EvaluationResult

                task_type = self._infer_tier4_task_type(span, results)
                if task_type is not None:
                    context = {
                        "span_id": str(span.span_id),
                        "agent_id": span.agent_id,
                        "agent_name": span.agent_name,
                        "framework": span.framework,
                        "operation_type": span.operation_type,
                        "output_text": output_text,
                        "tier1_2_3_results": [
                            {
                                "tier": r.tier_used,
                                "verdict": r.verdict,
                                "score": r.score,
                                "confidence": r.confidence,
                                "evaluation_type": r.evaluation_type,
                            }
                            for r in results
                        ],
                    }
                    llm_result = await self._tier4_dispatcher.dispatch(task_type, context)
                    if llm_result is not None:
                        eval_result = EvaluationResult(
                            result_id=uuid4(),
                            span_id=span.span_id,
                            trace_id=span.trace_id,
                            evaluation_type=_TIER4_EVAL_TYPES.get(task_type, "quality_regression"),  # type: ignore[arg-type]
                            tier_used=4,
                            score=llm_result["score"],
                            confidence=llm_result["confidence"],
                            verdict=llm_result["verdict"],
                            details={
                                "reasoning": llm_result.get("reasoning", ""),
                                "task_type": task_type,
                                "model": llm_result.get("model", ""),
                                "provider": llm_result.get("provider", ""),
                                "latency_ms": llm_result.get("latency_ms", 0.0),
                            },
                            model_used=llm_result.get("model"),
                            latency_ms=llm_result.get("latency_ms", 0.0),
                            timestamp=datetime.now(tz=UTC),
                            llm_call_made=True,
                        )
                        results.append(eval_result)

        return results

    def _infer_tier4_task_type(self, span: Span, results: list[EvaluationResult]) -> str | None:
        from eval.tier4.llm_fallback import TIER4_TASK_WHITELIST

        eval_types = {r.evaluation_type for r in results}
        if "faithfulness" in eval_types:
            task_type = "open_ended_quality"
            if task_type in TIER4_TASK_WHITELIST:
                return task_type
        op = span.operation_type
        if op == "tool_call":
            task_type = "complex_reasoning"
        elif op == "decision":
            task_type = "rubric_scoring"
        else:
            task_type = "open_ended_quality"
        return task_type if task_type in TIER4_TASK_WHITELIST else None
