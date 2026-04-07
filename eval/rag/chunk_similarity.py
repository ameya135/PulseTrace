"""Query–chunk cosine similarity (mpnet) with TF-IDF fallback for tests/CI."""

from __future__ import annotations

import os
import re
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def _tfidf_cosine(query: str, chunk: str) -> float:
    """TF-IDF cosine similarity in [0,1] without downloading embedding models."""
    try:
        vec = TfidfVectorizer(lowercase=True)
        m = vec.fit_transform([query, chunk])
        sim = cosine_similarity(m[0], m[1])[0, 0]
        return float(max(0.0, min(1.0, sim)))
    except Exception:
        return 0.0


class ChunkSimilarityScorer:
    """
    Cosine similarity between query and each chunk.
    Uses ``all-mpnet-base-v2`` when ``PULSETRACE_RAG_USE_EMBEDDINGS=1`` (default) and Tier 2 models load.
    Otherwise uses lexical cosine (CI-friendly).
    """

    def __init__(self, model: Any | None = None) -> None:
        self._model = model
        self._use_embeddings = os.getenv("PULSETRACE_RAG_USE_EMBEDDINGS", "1") == "1"

    def _encode(self, texts: list[str]) -> Any:
        if self._model is not None:
            return self._model.encode(texts, convert_to_numpy=True)
        if not self._use_embeddings:
            return None
        try:
            from eval.tier2.model_loader import get_model, load_models

            load_models()
            self._model = get_model("mpnet")
            return self._model.encode(texts, convert_to_numpy=True)
        except Exception:
            return None

    def score(self, query: str, chunks: list[str]) -> list[float]:
        if not chunks:
            return []
        emb = self._encode([query, *chunks])
        if emb is not None:
            import numpy as np

            qv = emb[0]
            out: list[float] = []
            for i in range(1, len(emb)):
                cv = emb[i]
                denom = float(np.linalg.norm(qv) * np.linalg.norm(cv) + 1e-8)
                out.append(float(np.dot(qv, cv) / denom))
            return out
        return [_tfidf_cosine(query, ch) for ch in chunks]
