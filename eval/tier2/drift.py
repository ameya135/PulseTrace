# eval/tier2/drift.py
from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

import numpy as np
from pulsetrace_core.models import EvaluationResult
from sentence_transformers import SentenceTransformer


class DriftDetector:
    """
    CUSUM-based semantic drift detector using all-mpnet-base-v2.
    Computes cosine distance from session baseline and flags when
    cumulative sum deviates significantly.
    """

    def __init__(
        self,
        session_id: str,
        model: SentenceTransformer,
        cusum_threshold: float = 3.0,
        drift_threshold: float = 0.3,
    ) -> None:
        self._session_id = session_id
        self._model = model
        self._cusum_threshold = cusum_threshold
        self._drift_threshold = drift_threshold
        self._baseline: np.ndarray | None = None
        self._cusum: float = 0.0
        self._count: int = 0
        self._lock = threading.Lock()

    def update(
        self,
        text: str,
        span_id: UUID | None = None,
        trace_id: UUID | None = None,
    ) -> EvaluationResult | None:
        t0 = time.perf_counter()
        embedding = self._model.encode([text], convert_to_numpy=True)[0]
        latency_ms = (time.perf_counter() - t0) * 1000

        with self._lock:
            self._count += 1

            if self._baseline is None:
                self._baseline = embedding
                return None

            # Cosine distance from baseline
            cos_sim = float(
                np.dot(self._baseline, embedding)
                / (np.linalg.norm(self._baseline) * np.linalg.norm(embedding) + 1e-8)
            )
            distance = 1.0 - cos_sim

            # CUSUM update
            self._cusum = max(0.0, self._cusum + distance - self._drift_threshold)
            cusum_val = self._cusum

        if cusum_val > self._cusum_threshold:
            return EvaluationResult(
                result_id=uuid4(),
                span_id=span_id or uuid4(),
                trace_id=trace_id or uuid4(),
                evaluation_type="session_degradation",
                tier_used=2,
                score=min(1.0, max(0.0, 1.0 - distance)),
                confidence=0.80,
                verdict="warn",
                details={
                    "cusum": cusum_val,
                    "distance": distance,
                    "session_id": self._session_id,
                },
                model_used="all-mpnet-base-v2",
                latency_ms=latency_ms,
                timestamp=datetime.now(tz=UTC),
                llm_call_made=False,
            )
        return None
