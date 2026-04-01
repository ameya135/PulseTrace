# eval/tier2/loop_convergence.py
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID, uuid4

import numpy as np
from pulsetrace_core.models import EvaluationResult


class LoopConvergenceDetector:
    """
    Detects semantic loop convergence by tracking cosine similarity of
    agent outputs over a sliding window using all-MiniLM-L6-v2.
    """

    def __init__(self, similarity_threshold: float = 0.95, window: int = 3) -> None:
        self._threshold = similarity_threshold
        self._window = window
        self._buffers: dict[str, list[np.ndarray]] = defaultdict(list)
        # Load model lazily to avoid import-time cost
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer("all-MiniLM-L6-v2")

    def check(
        self,
        agent_id: str,
        output: str,
        span_id: UUID | None,
        trace_id: UUID | None,
    ) -> EvaluationResult | None:
        embedding = self._model.encode([output], convert_to_numpy=True)[0]
        buf = self._buffers[agent_id]
        buf.append(embedding)
        if len(buf) > self._window:
            buf.pop(0)

        if len(buf) < self._window:
            return None

        # Check all pairwise cosine similarities in window
        sims = []
        for i in range(len(buf) - 1):
            cos = float(
                np.dot(buf[i], buf[-1]) / (np.linalg.norm(buf[i]) * np.linalg.norm(buf[-1]) + 1e-8)
            )
            sims.append(cos)

        avg_sim = float(np.mean(sims))
        if avg_sim >= self._threshold:
            # Clamp to [0.0, 1.0] to guard against floating-point overshoot
            score = min(1.0, max(0.0, avg_sim))
            return EvaluationResult(
                result_id=uuid4(),
                span_id=span_id or uuid4(),
                trace_id=trace_id or uuid4(),
                evaluation_type="loop_convergence",
                tier_used=2,
                score=score,
                confidence=0.85,
                verdict="warn" if avg_sim < 0.98 else "fail",
                details={"avg_similarity": avg_sim, "window": self._window},
                model_used="all-MiniLM-L6-v2",
                latency_ms=0.0,
                timestamp=datetime.now(tz=UTC),
                llm_call_made=False,
            )
        return None
