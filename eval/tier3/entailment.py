# eval/tier3/entailment.py
from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pulsetrace_core.models import EvaluationResult, Span

from eval.utils.model import get_model_loader
from eval.utils.text import extract_input_text, extract_output_text

logger = logging.getLogger(__name__)


class EntailmentEvaluator:
    """Evaluator for natural language inference (entailment, contradiction, neutral)."""

    _LABEL_MAP: dict[str, str] = {
        "ENTAILMENT": "entailment",
        "entailment": "entailment",
        "NEUTRAL": "neutral",
        "neutral": "neutral",
        "CONTRADICTION": "contradiction",
        "contradiction": "contradiction",
    }

    # Configuration
    UNKNOWN_VERDICT_CONFIDENCE_MULTIPLIER: float = 0.8

    def __init__(self, pipeline: Any | None = None) -> None:
        """
        Initialize the entailment evaluator.

        Args:
            pipeline: Pre-loaded NLI pipeline (if None, will load from shared cache)
        """
        self._model_name = os.getenv("PULSETRACE_NLI_MODEL", "cross-encoder/nli-deberta-v3-base")
        if pipeline is not None:
            self._pipeline = pipeline
            self._pipeline_loader = None
        else:
            self._pipeline = None
            self._pipeline_loader = get_model_loader(
                "tier3_nli",
                lambda: self._load_nli_pipeline(),
            )

    def _load_nli_pipeline(self) -> Any:
        """Load NLI pipeline."""
        from transformers import pipeline as hf_pipeline

        return hf_pipeline(
            "text-classification",
            model=self._model_name,
            device=-1,
            top_k=None,
        )

    def _ensure_pipeline(self) -> Any:
        """Get or load the pipeline (thread-safe via ModelLoader)."""
        if self._pipeline_loader is not None:
            return self._pipeline_loader.get(fallback=None)
        return self._pipeline

    def evaluate_pair(self, premise: str, hypothesis: str) -> dict[str, Any]:
        """
        Evaluate entailment between premise and hypothesis.

        Args:
            premise: The premise statement
            hypothesis: The hypothesis to test

        Returns:
            Dictionary with label, score, and latency
        """
        t0 = time.perf_counter()
        pipe = self._ensure_pipeline()

        if pipe is None:
            logger.warning("NLI pipeline not available, returning neutral")
            return {
                "label": "neutral",
                "score": 0.5,
                "latency_ms": (time.perf_counter() - t0) * 1000,
            }

        raw = pipe(f"{premise} [SEP] {hypothesis}")
        latency_ms = (time.perf_counter() - t0) * 1000

        # Robust response parsing
        scores = self._parse_nli_output(raw)

        if not scores:
            logger.warning("Could not parse NLI output")
            return {
                "label": "neutral",
                "score": 0.5,
                "latency_ms": latency_ms,
            }

        best = max(scores, key=lambda x: x["score"])
        label = self._LABEL_MAP.get(best["label"], best["label"])

        return {
            "label": label,
            "score": float(best["score"]),
            "latency_ms": latency_ms,
        }

    def _parse_nli_output(self, raw: Any) -> list[dict[str, Any]]:
        """
        Parse NLI pipeline output into consistent format.

        Handles various response formats from transformers.
        """
        if raw is None:
            return []

        # Single dict
        if isinstance(raw, dict):
            if "score" in raw and "label" in raw:
                return [raw]
            # Check for keys with scores
            return [{"label": k, "score": v} for k, v in raw.items() if isinstance(v, int | float)]

        # List of results
        if isinstance(raw, list):
            if len(raw) > 0:
                # First element is list of results
                if isinstance(raw[0], list):
                    return raw[0]
                # Single dict
                if isinstance(raw[0], dict):
                    return [raw[0]]
            return []

        # Single value
        if isinstance(raw, int | float):
            return [{"label": "result", "score": float(raw)}]

        logger.warning(f"Unexpected NLI output format: {type(raw)}")
        return []

    def evaluate(self, span: Span) -> EvaluationResult | None:
        """
        Evaluate a span using entailment.

        Args:
            span: The span to evaluate

        Returns:
            EvaluationResult or None if evaluation cannot be performed
        """
        output_text = extract_output_text(span)
        if output_text is None:
            logger.debug("No output text found in span")
            return None

        premise = extract_input_text(span)
        if not premise:
            logger.debug("No input text found in span")
            return None

        pair_result = self.evaluate_pair(premise, output_text)
        label = pair_result["label"]
        score = pair_result["score"]
        latency_ms = pair_result["latency_ms"]

        # Map NLI labels to verdicts
        if label == "entailment":
            verdict = "pass"
            confidence = min(1.0, score)
        elif label == "contradiction":
            verdict = "fail"
            confidence = min(1.0, score)
        else:  # neutral
            verdict = "unknown"
            confidence = min(1.0, score) * self.UNKNOWN_VERDICT_CONFIDENCE_MULTIPLIER

        return EvaluationResult(
            result_id=uuid4(),
            span_id=span.span_id,
            trace_id=span.trace_id,
            evaluation_type="faithfulness",
            tier_used=3,
            score=score,
            confidence=confidence,
            verdict=verdict,  # type: ignore[arg-type]
            details={
                "label": label,
                "premise_length": len(premise),
                "hypothesis_length": len(output_text),
            },
            model_used=self._model_name,
            latency_ms=latency_ms,
            timestamp=datetime.now(tz=UTC),
            llm_call_made=False,
        )
