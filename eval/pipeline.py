from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pulsetrace_core.models import EvaluationResult, Span

    from eval.tier2.drift import DriftDetector

logger = logging.getLogger(__name__)

_MAX_DRIFT_SESSIONS = 500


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

    def evaluate(self, span: Span) -> list[EvaluationResult]:
        """Run Tier 1. Escalate to Tier 2 for inconclusive results."""
        results: list[EvaluationResult] = []

        # Schema validation
        schema_result = self._schema_validator.evaluate(span)
        results.append(schema_result)

        # Token stats
        token_result = self._token_stats.evaluate(span)
        results.append(token_result)

        # Isolation forest
        self._isolation_forest.fit_one(
            {
                "cost": float(span.cost_usd or 0.0),
                "tokens": float((span.input_tokens or 0) + (span.output_tokens or 0)),
                "duration": float(span.duration_ms or 0.0),
            }
        )
        forest_result = self._isolation_forest.evaluate(span)
        results.append(forest_result)

        output_text = _extract_output_text(span)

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

        return results
