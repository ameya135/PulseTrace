"""RAG faithfulness pipeline tests."""

from __future__ import annotations

import os

# CI-friendly: TF-IDF chunk similarity, no embedding downloads
os.environ.setdefault("PULSETRACE_RAG_USE_EMBEDDINGS", "0")


class TestBM25Scorer:
    def test_relevant_chunk_scores_higher(self) -> None:
        from eval.rag.bm25_scorer import BM25Scorer

        scorer = BM25Scorer()
        query = "What is the capital of France?"
        chunks = [
            "Paris is the capital of France.",
            "Python is a programming language.",
            "France is in Europe. Paris is its capital city.",
        ]
        scores = scorer.score(query, chunks)
        assert scores[0] > scores[1]
        assert scores[2] > scores[1]

    def test_empty_chunks_returns_empty(self) -> None:
        from eval.rag.bm25_scorer import BM25Scorer

        scorer = BM25Scorer()
        assert scorer.score("query", []) == []

    def test_scores_are_non_negative(self) -> None:
        from eval.rag.bm25_scorer import BM25Scorer

        scorer = BM25Scorer()
        scores = scorer.score("test", ["doc one", "doc two"])
        assert all(s >= 0.0 for s in scores)


class TestChunkSimilarity:
    def test_similar_chunks_score_high(self) -> None:
        from eval.rag.chunk_similarity import ChunkSimilarityScorer

        scorer = ChunkSimilarityScorer()
        query = "machine learning algorithms neural networks"
        chunks = ["machine learning and neural networks for deep learning"]
        scores = scorer.score(query, chunks)
        assert scores[0] > 0.25

    def test_dissimilar_chunks_score_low(self) -> None:
        from eval.rag.chunk_similarity import ChunkSimilarityScorer

        scorer = ChunkSimilarityScorer()
        query = "machine learning algorithms"
        chunks = ["recipe for chocolate cake"]
        scores = scorer.score(query, chunks)
        assert scores[0] < 0.3


class TestClaimGrounder:
    def test_supported_claim_scores_high(self) -> None:
        from eval.rag.claim_grounder import ClaimGrounder

        grounder = ClaimGrounder()
        result = grounder.verify_claims(
            response="Paris is the capital of France.",
            context="France is a country in Europe. Its capital city is Paris.",
        )
        assert result.supported_ratio >= 0.8
        assert result.total_claims >= 1

    def test_unsupported_claim_scores_low(self) -> None:
        from eval.rag.claim_grounder import ClaimGrounder

        grounder = ClaimGrounder()
        result = grounder.verify_claims(
            response="Tokyo is the capital of France.",
            context="France is a country in Europe. Its capital city is Paris.",
        )
        assert result.supported_ratio < 0.5


class TestEntityDetector:
    def test_entity_in_context_not_flagged(self) -> None:
        from eval.rag.entity_detector import EntityDetector

        detector = EntityDetector()
        result = detector.check(
            response="Barack Obama was the 44th president.",
            context="Barack Obama served as the 44th President of the United States.",
        )
        assert result.hallucinated_entities == []

    def test_entity_not_in_context_flagged(self) -> None:
        from eval.rag.entity_detector import EntityDetector

        detector = EntityDetector()
        result = detector.check(
            response="John Smith founded Google in 1998.",
            context="Google was founded by Larry Page and Sergey Brin.",
        )
        assert "John Smith" in result.hallucinated_entities


def test_rag_pipeline_runs() -> None:
    from eval.rag.pipeline import RAGFaithfulnessPipeline

    pipe = RAGFaithfulnessPipeline()
    out = pipe.run(
        query="capital of France?",
        chunks=["Paris is the capital of France.", "Python tips"],
        response="Paris is the capital of France.",
        context="France is in Europe. Paris is its capital.",
    )
    assert out.aggregate_score >= 0.0
    assert len(out.bm25_scores) == 2
