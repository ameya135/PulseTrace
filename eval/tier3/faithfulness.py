# eval/tier3/faithfulness.py
from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pulsetrace_core.models import EvaluationResult, Span


class FaithfulnessEvaluator:
    def __init__(self, pipeline: Any | None = None) -> None:  # noqa: ANN401  # noqa: ANN401
        self._pipeline = pipeline
        self._model_name = os.getenv(
            "PULSETRACE_MINICHECK_MODEL", "lytosome/minicheck-flan-t5-large"
        )

    def _ensure_pipeline(self) -> Any:  # noqa: ANN401  # noqa: ANN401
        if self._pipeline is None:
            from transformers import pipeline as hf_pipeline

            self._pipeline = hf_pipeline(
                "text2text-generation",
                model=self._model_name,
                device=-1,
            )
        return self._pipeline

    def evaluate_claim(self, claim: str, document: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        pipe = self._ensure_pipeline()
        prompt = (
            f"Check if the claim is supported by the document.\n"
            f"Document: {document}\nClaim: {claim}\nAnswer yes or no:"
        )
        raw = pipe(prompt, max_new_tokens=10)
        latency_ms = (time.perf_counter() - t0) * 1000

        generated = raw[0]["generated_text"].strip().lower() if raw else ""

        if generated.startswith("yes"):
            label = "supported"
            score = 0.9
        elif generated.startswith("no"):
            label = "unsupported"
            score = 0.9
        else:
            label = "unsupported"
            score = 0.5

        return {
            "label": label,
            "score": score,
            "raw_output": generated,
            "latency_ms": latency_ms,
        }

    def evaluate(self, span: Span) -> EvaluationResult | None:
        from eval.pipeline import _extract_output_text

        output_text = _extract_output_text(span)
        if output_text is None:
            return None

        document = self._extract_input_text(span)
        if not document:
            return None

        claim = output_text
        result = self.evaluate_claim(claim=claim, document=document)
        label = result["label"]
        score = result["score"]
        latency_ms = result["latency_ms"]

        if label == "supported":
            verdict = "pass"
            confidence = score
        else:
            verdict = "warn"
            confidence = score

        return EvaluationResult(
            result_id=uuid4(),
            span_id=span.span_id,
            trace_id=span.trace_id,
            evaluation_type="faithfulness",
            tier_used=3,
            score=score,
            confidence=confidence,
            verdict=verdict,
            details={"label": label, "raw_output": result["raw_output"]},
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
