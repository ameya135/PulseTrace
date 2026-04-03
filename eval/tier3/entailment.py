# eval/tier3/entailment.py
from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pulsetrace_core.models import EvaluationResult, Span


class EntailmentEvaluator:
    _LABEL_MAP: dict[str, str] = {
        "ENTAILMENT": "entailment",
        "entailment": "entailment",
        "NEUTRAL": "neutral",
        "neutral": "neutral",
        "CONTRADICTION": "contradiction",
        "contradiction": "contradiction",
    }

    def __init__(self, pipeline: Any | None = None) -> None:  # noqa: ANN401
        self._pipeline = pipeline
        self._model_name = os.getenv("PULSETRACE_NLI_MODEL", "cross-encoder/nli-deberta-v3-base")

    def _ensure_pipeline(self) -> Any:  # noqa: ANN401
        if self._pipeline is None:
            from transformers import pipeline as hf_pipeline

            self._pipeline = hf_pipeline(
                "text-classification",
                model=self._model_name,
                device=-1,
                top_k=None,
            )
        return self._pipeline

    def evaluate_pair(self, premise: str, hypothesis: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        pipe = self._ensure_pipeline()
        raw = pipe(f"{premise} [SEP] {hypothesis}")
        latency_ms = (time.perf_counter() - t0) * 1000

        if isinstance(raw, list) and len(raw) > 0 and isinstance(raw[0], list):
            scores = raw[0]
        elif isinstance(raw, list) and len(raw) > 0:
            scores = raw
        else:
            scores = [raw]

        best = max(scores, key=lambda x: x["score"])
        label = self._LABEL_MAP.get(best["label"], best["label"])

        return {
            "label": label,
            "score": float(best["score"]),
            "latency_ms": latency_ms,
        }

    def evaluate(self, span: Span) -> EvaluationResult | None:
        from eval.pipeline import _extract_output_text

        output_text = _extract_output_text(span)
        if output_text is None:
            return None

        premise = self._extract_input_text(span)
        if not premise:
            return None

        pair_result = self.evaluate_pair(premise, output_text)
        label = pair_result["label"]
        score = pair_result["score"]
        latency_ms = pair_result["latency_ms"]

        if label == "entailment":
            verdict = "pass"
            confidence = min(1.0, score)
        elif label == "contradiction":
            verdict = "fail"
            confidence = min(1.0, score)
        else:
            verdict = "unknown"
            confidence = min(1.0, score) * 0.8

        return EvaluationResult(
            result_id=uuid4(),
            span_id=span.span_id,
            trace_id=span.trace_id,
            evaluation_type="faithfulness",
            tier_used=3,
            score=score,
            confidence=confidence,
            verdict=verdict,
            details={"label": label, "premise_length": len(premise)},
            model_used=self._model_name,
            latency_ms=latency_ms,
            timestamp=datetime.now(tz=UTC),
            llm_call_made=False,
        )

    @staticmethod
    def _extract_input_text(span: Span) -> str | None:
        payload = span.input_payload
        if payload is None:
            return None
        for key in ("text", "content", "input", "message", "prompt", "query"):
            value = payload.get(key)
            if isinstance(value, str):
                return value
        parts = [v for v in payload.values() if isinstance(v, str)]
        return " ".join(parts) if parts else None
