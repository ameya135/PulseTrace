from __future__ import annotations

import math
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pulsetrace_core.models import EvaluationResult, Span


class TokenStatsEvaluator:
    """Tier 1: Rolling Z-score per agent for token usage anomaly detection."""

    def __init__(self, z_threshold: float = 3.0) -> None:
        self._z_threshold = z_threshold
        self._history: dict[str, list[int]] = defaultdict(list)

    def update(self, agent_id: str, input_tokens: int, output_tokens: int) -> None:
        self._history[agent_id].append(input_tokens + output_tokens)

    def evaluate(self, span: Span) -> EvaluationResult:
        if span.input_tokens is None and span.output_tokens is None:
            return self._make_result(span, "pass", 1.0, 1.0)

        total = (span.input_tokens or 0) + (span.output_tokens or 0)
        # Compute Z-score against existing history before adding the current observation
        history = self._history[span.agent_id]

        if len(history) < 5:
            self.update(span.agent_id, span.input_tokens or 0, span.output_tokens or 0)
            return self._make_result(span, "pass", 1.0, 0.5)

        mean = sum(history) / len(history)
        variance = sum((x - mean) ** 2 for x in history) / len(history)
        stdev = math.sqrt(variance) if variance > 0 else 1.0
        z = abs((total - mean) / stdev)
        self.update(span.agent_id, span.input_tokens or 0, span.output_tokens or 0)

        if z > self._z_threshold:
            score = max(0.0, 1.0 - z / 10.0)
            return self._make_result(span, "warn", score, 0.9, details={"z_score": z})
        return self._make_result(span, "pass", 1.0, 1.0)

    def _make_result(
        self,
        span: Span,
        verdict: str,
        score: float,
        confidence: float,
        details: dict[str, Any] | None = None,
    ) -> EvaluationResult:
        return EvaluationResult(
            result_id=uuid4(),
            span_id=span.span_id,
            trace_id=span.trace_id,
            evaluation_type="cost_anomaly",
            tier_used=1,
            score=score,
            confidence=confidence,
            verdict=verdict,  # type: ignore[arg-type]
            latency_ms=0.0,
            timestamp=datetime.now(tz=UTC),
            llm_call_made=False,
            details=details or {},
        )
