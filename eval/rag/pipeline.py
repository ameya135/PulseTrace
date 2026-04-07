"""Orchestrates BM25, chunk similarity, claims, and entity checks."""

from __future__ import annotations

from dataclasses import dataclass, field

from eval.rag.bm25_scorer import BM25Scorer
from eval.rag.chunk_similarity import ChunkSimilarityScorer
from eval.rag.claim_grounder import ClaimGrounder, ClaimGrounderResult
from eval.rag.entity_detector import EntityDetector, EntityDetectorResult


@dataclass
class RAGFaithfulnessResult:
    bm25_scores: list[float]
    chunk_cosine_scores: list[float]
    claims: ClaimGrounderResult
    entities: EntityDetectorResult
    aggregate_score: float
    details: dict[str, object] = field(default_factory=dict)


class RAGFaithfulnessPipeline:
    """End-to-end RAG faithfulness scoring."""

    def __init__(self) -> None:
        self._bm25 = BM25Scorer()
        self._sim = ChunkSimilarityScorer()
        self._claims = ClaimGrounder()
        self._entities = EntityDetector()

    def run(
        self,
        *,
        query: str,
        chunks: list[str],
        response: str,
        context: str,
    ) -> RAGFaithfulnessResult:
        bm25_scores = self._bm25.score(query, chunks)
        cos_scores = self._sim.score(query, chunks)
        claim_res = self._claims.verify_claims(response=response, context=context)
        ent_res = self._entities.check(response=response, context=context)

        # Aggregate: blend claim support with entity penalty and retrieval signals
        ent_penalty = min(1.0, len(ent_res.hallucinated_entities) * 0.15)
        base = max(0.0, claim_res.supported_ratio - ent_penalty)
        avg_cos = sum(cos_scores) / len(cos_scores) if cos_scores else 0.0
        bm25_mean = sum(bm25_scores) / len(bm25_scores) if bm25_scores else 0.0
        bm25_norm = bm25_mean / (max(bm25_scores) + 1e-6) if bm25_scores else 0.0
        aggregate = 0.5 * base + 0.25 * avg_cos + 0.25 * min(1.0, max(0.0, bm25_norm))

        return RAGFaithfulnessResult(
            bm25_scores=bm25_scores,
            chunk_cosine_scores=cos_scores,
            claims=claim_res,
            entities=ent_res,
            aggregate_score=float(aggregate),
            details={
                "chunk_count": len(chunks),
                "bm25_mean": sum(bm25_scores) / max(len(bm25_scores), 1),
            },
        )
