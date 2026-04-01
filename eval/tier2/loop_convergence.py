# eval/tier2/loop_convergence.py
from __future__ import annotations

import itertools
import threading
import time
from collections import OrderedDict, deque
from datetime import UTC, datetime
from uuid import UUID, uuid4

import numpy as np
from pulsetrace_core.models import EvaluationResult
from sentence_transformers import SentenceTransformer

_MAX_AGENTS = 1000


class _BoundedBufferDict:
    """OrderedDict-based LRU cache for per-agent embedding deques."""

    def __init__(self, maxsize: int, window: int) -> None:
        self._maxsize = maxsize
        self._window = window
        self._store: OrderedDict[str, deque[np.ndarray]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> deque[np.ndarray]:
        with self._lock:
            if key not in self._store:
                if len(self._store) >= self._maxsize:
                    self._store.popitem(last=False)  # evict oldest
                self._store[key] = deque(maxlen=self._window)
            self._store.move_to_end(key)
            return self._store[key]


class LoopConvergenceDetector:
    """
    Detects semantic loop convergence by tracking cosine similarity of
    agent outputs over a sliding window using all-MiniLM-L6-v2.
    """

    def __init__(
        self,
        model: SentenceTransformer,
        similarity_threshold: float = 0.95,
        window: int = 3,
    ) -> None:
        self._model = model
        self._threshold = similarity_threshold
        self._window = window
        self._buffers = _BoundedBufferDict(maxsize=_MAX_AGENTS, window=window)
        self._agent_locks: dict[str, threading.Lock] = {}
        self._dict_lock = threading.Lock()

    def _get_agent_lock(self, agent_id: str) -> threading.Lock:
        with self._dict_lock:
            if agent_id not in self._agent_locks:
                self._agent_locks[agent_id] = threading.Lock()
            return self._agent_locks[agent_id]

    def check(
        self,
        agent_id: str,
        output: str,
        span_id: UUID | None,
        trace_id: UUID | None,
    ) -> EvaluationResult | None:
        t0 = time.perf_counter()
        embedding = self._model.encode([output], convert_to_numpy=True)[0]
        latency_ms = (time.perf_counter() - t0) * 1000

        agent_lock = self._get_agent_lock(agent_id)
        with agent_lock:
            buf = self._buffers.get(agent_id)
            buf.append(embedding)

            if len(buf) < self._window:
                return None

            # All-pairs cosine similarity
            buf_list = list(buf)
            sims = [
                float(
                    np.dot(buf_list[i], buf_list[j])
                    / (np.linalg.norm(buf_list[i]) * np.linalg.norm(buf_list[j]) + 1e-8)
                )
                for i, j in itertools.combinations(range(len(buf_list)), 2)
            ]
            avg_sim = float(np.mean(sims))

        if avg_sim >= self._threshold:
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
                latency_ms=latency_ms,
                timestamp=datetime.now(tz=UTC),
                llm_call_made=False,
            )
        return None
