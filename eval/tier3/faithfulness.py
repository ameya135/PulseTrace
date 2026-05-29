# eval/tier3/faithfulness.py
from __future__ import annotations

import logging
import os
import re
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pulsetrace_core.models import EvaluationResult, Span

from eval.utils.model import ModelLoader, get_model_loader
from eval.utils.text import extract_input_text, extract_output_text, sanitize_for_prompt

logger = logging.getLogger(__name__)


class FaithfulnessEvaluator:
    """Evaluator for fact-checking using MiniCheck model."""

    def __init__(self, pipeline: Any | None = None) -> None:
        """
        Initialize the faithfulness evaluator.

        Args:
            pipeline: Pre-loaded MiniCheck pipeline (if None, will load from shared cache)
        """
        self._pipeline_loader: ModelLoader | None
        if pipeline is None:
            # Get from shared model loader (thread-safe)
            self._pipeline_loader = get_model_loader(
                "tier3_minicheck", lambda: self._load_minicheck_pipeline()
            )
        else:
            self._pipeline = pipeline
            self._pipeline_loader = None

        self._model_name = os.getenv(
            "PULSETRACE_MINICHECK_MODEL", "lytosome/minicheck-flan-t5-large"
        )

    def _load_minicheck_pipeline(self) -> Any:
        """Load MiniCheck pipeline."""
        from transformers import pipeline as hf_pipeline

        return hf_pipeline(
            "text2text-generation",
            model=self._model_name,
            device=-1,
        )

    def _ensure_pipeline(self) -> Any:
        """Get or load the pipeline (thread-safe via ModelLoader)."""
        if self._pipeline_loader:
            return self._pipeline_loader.get(fallback=None)
        return self._pipeline

    def evaluate_claim(self, claim: str, document: str) -> dict[str, Any]:
        """
        Evaluate whether a claim is supported by a document.

        Args:
            claim: The claim to evaluate
            document: The source document

        Returns:
            Dictionary with label, score, raw_output, and latency
        """
        t0 = time.perf_counter()
        pipe = self._ensure_pipeline()

        if pipe is None:
            logger.warning("MiniCheck pipeline not available, returning unsupported")
            return {
                "label": "unsupported",
                "score": 0.5,
                "raw_output": "",
                "latency_ms": (time.perf_counter() - t0) * 1000,
            }

        # Sanitize inputs to prevent prompt injection
        claim = sanitize_for_prompt(claim, max_length=1000)
        document = sanitize_for_prompt(document, max_length=5000)

        prompt = (
            "Check if the claim is supported by the document.\n"
            f"Document: {document}\nClaim: {claim}\nAnswer yes or no:"
        )

        raw = pipe(prompt, max_new_tokens=10)
        latency_ms = (time.perf_counter() - t0) * 1000

        generated_value = ""
        if raw and isinstance(raw[0], dict):
            generated_value = raw[0].get("generated_text", "")
        generated = str(generated_value).strip().lower()

        # Robust parsing with case-insensitive matching
        label, score = self._parse_output(generated)

        return {
            "label": label,
            "score": score,
            "raw_output": generated,
            "latency_ms": latency_ms,
        }

    def _parse_output(self, generated: str) -> tuple[str, float]:
        """
        Parse MiniCheck output with robust matching.

        Args:
            generated: Generated text from model

        Returns:
            Tuple of (label, score)
        """
        generated_lower = generated.lower().strip()

        # Try various yes/no patterns
        yes_patterns = ["yes", "yep", "y", "true", "supported"]
        no_patterns = ["no", "nope", "n", "false", "not supported", "unsupported"]

        for pattern in yes_patterns:
            if re.search(rf"\b{pattern}\b", generated_lower):
                return ("supported", 0.9)

        for pattern in no_patterns:
            if re.search(rf"\b{pattern}\b", generated_lower):
                return ("unsupported", 0.9)

        # Default to unsupported with lower confidence
        return ("unsupported", 0.5)

    def evaluate(self, span: Span) -> EvaluationResult | None:
        """
        Evaluate a span for faithfulness.

        Args:
            span: The span to evaluate

        Returns:
            EvaluationResult or None if evaluation cannot be performed
        """
        output_text = extract_output_text(span)
        if output_text is None:
            logger.debug("No output text found in span")
            return None

        document = extract_input_text(span)
        if not document:
            logger.debug("No input text found in span")
            return None

        claim = output_text
        result = self.evaluate_claim(claim=claim, document=document)
        label = result["label"]
        score = result["score"]
        latency_ms = result["latency_ms"]

        # Map labels to verdicts
        if label == "supported":
            verdict = "pass"
            confidence = score
        else:  # unsupported
            verdict = "fail"  # Changed from "warn" for better semantic alignment
            confidence = score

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
                "raw_output": result["raw_output"],
                "claim_length": len(claim),
                "document_length": len(document),
            },
            model_used=self._model_name,
            latency_ms=latency_ms,
            timestamp=datetime.now(tz=UTC),
            llm_call_made=False,
        )
