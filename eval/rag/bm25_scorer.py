"""BM25 relevance scoring for retrieved chunks."""

from __future__ import annotations

from rank_bm25 import BM25Okapi


class BM25Scorer:
    """BM25Okapi over tokenized chunks."""

    def score(self, query: str, chunks: list[str]) -> list[float]:
        if not chunks:
            return []
        tokenized = [doc.lower().split() for doc in chunks]
        bm25 = BM25Okapi(tokenized)
        scores: list[float] = bm25.get_scores(query.lower().split()).tolist()
        return scores
