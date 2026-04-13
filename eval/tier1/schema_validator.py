from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from pulsetrace_core.models import EvaluationResult, Span


class SchemaValidator:
    """Tier 1: Schema validation — checks span status field."""

    def evaluate(self, span: Span) -> EvaluationResult:
        if span.status == "error":
            verdict = "warn"
            score = 0.3
        elif span.status == "timeout":
            verdict = "warn"
            score = 0.5
        else:
            verdict = "pass"
            score = 1.0

        return EvaluationResult(
            result_id=uuid4(),
            span_id=span.span_id,
            trace_id=span.trace_id,
            evaluation_type="quality_regression",
            tier_used=1,
            score=score,
            confidence=1.0,
            verdict=verdict,  # type: ignore[arg-type]
            latency_ms=0.0,
            timestamp=datetime.now(tz=UTC),
            llm_call_made=False,
        )
