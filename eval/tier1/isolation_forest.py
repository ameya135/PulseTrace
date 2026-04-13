from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from pulsetrace_core.models import EvaluationResult, Span

if TYPE_CHECKING:
    from sklearn.ensemble import IsolationForest as _IsolationForest


class IsolationForestEvaluator:
    """
    Tier 1: scikit-learn IsolationForest on session feature vectors.
    Features: cost_usd, total_tokens, duration_ms.
    Refits periodically as new observations arrive.
    """

    def __init__(self, contamination: float = 0.05, min_samples: int = 20) -> None:
        self._contamination = contamination
        self._min_samples = min_samples
        self._observations: list[list[float]] = []
        self._model: _IsolationForest | None = None

    def fit_one(self, features: dict[str, float]) -> None:
        """Add one observation and refit the model."""
        row = [
            float(features.get("cost", 0.0)),
            float(features.get("tokens", 0.0)),
            float(features.get("duration", 0.0)),
        ]
        self._observations.append(row)
        if len(self._observations) >= self._min_samples:
            self._refit()

    def _refit(self) -> None:
        try:
            from sklearn.ensemble import IsolationForest

            self._model = IsolationForest(
                contamination=self._contamination,
                random_state=42,
            )
            self._model.fit(self._observations)
        except ImportError:
            pass

    def _is_extreme_outlier(self, features: list[float]) -> bool:
        """Fallback: flag if any feature deviates >50x from the training mean."""
        if len(self._observations) < self._min_samples:
            return False
        n = len(self._observations)
        for col_idx in range(len(features)):
            col_mean = sum(row[col_idx] for row in self._observations) / n
            if col_mean > 0 and features[col_idx] > col_mean * 50:
                return True
        return False

    def evaluate(self, span: Span) -> EvaluationResult:
        features = [
            float(span.cost_usd or 0.0),
            float((span.input_tokens or 0) + (span.output_tokens or 0)),
            float(span.duration_ms or 0.0),
        ]

        verdict = "pass"
        score = 1.0
        confidence = 0.7

        if self._model is not None:
            prediction = self._model.predict([features])[0]
            anomaly_score = self._model.score_samples([features])[0]
            if prediction == -1:  # outlier flagged by IsolationForest
                verdict = "warn"
                score = max(0.0, min(1.0, (anomaly_score + 0.5)))
                confidence = 0.8
            elif self._is_extreme_outlier(features):
                # Fallback: IsolationForest may be degenerate (zero-variance data)
                verdict = "warn"
                score = 0.1
                confidence = 0.6
        elif self._is_extreme_outlier(features):
            verdict = "warn"
            score = 0.1
            confidence = 0.6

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
        )
