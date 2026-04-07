"""Sentence-level claim verification against context (lexical default; optional MiniCheck)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from eval.tier3.faithfulness import FaithfulnessEvaluator


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _lexical_support(claim: str, document: str) -> float:
    """
    Fraction of significant tokens in claim that appear in document.
    Any capitalized proper noun in the claim must appear in the document (anti-hallucination).
    """
    doc_l = document.lower()
    # Proper nouns: reject claim if a named entity is not grounded in the document
    for proper in re.findall(r"\b[A-Z][a-z]{2,}\b", claim):
        if proper.lower() not in doc_l:
            return 0.0
    words = [w for w in re.findall(r"[a-zA-Z]{3,}", claim)]
    if not words:
        return 1.0
    hit = sum(1 for w in words if w.lower() in doc_l)
    return hit / len(words)


@dataclass
class ClaimGrounderResult:
    supported_ratio: float
    total_claims: int
    supported_claims: int
    per_claim: list[dict[str, float | str]]


class ClaimGrounder:
    """Segments response into claims and verifies each against context."""

    def __init__(self, faithfulness: "FaithfulnessEvaluator | None" = None) -> None:
        self._faith = faithfulness
        self._use_minicheck = os.getenv("PULSETRACE_RAG_USE_MINICHECK", "0") == "1"

    def verify_claims(self, response: str, context: str) -> ClaimGrounderResult:
        claims = _sentences(response)
        if not claims:
            return ClaimGrounderResult(
                supported_ratio=1.0,
                total_claims=0,
                supported_claims=0,
                per_claim=[],
            )
        per: list[dict[str, float | str]] = []
        supported = 0
        faith = self._faith
        if self._use_minicheck and faith is None:
            from eval.tier3.faithfulness import FaithfulnessEvaluator

            faith = FaithfulnessEvaluator()

        for claim in claims:
            if self._use_minicheck and faith is not None:
                r = faith.evaluate_claim(claim=claim, document=context)
                supported_flag = str(r.get("label")) == "supported"
                per.append(
                    {
                        "claim": claim,
                        "score": float(r.get("score", 0.0)),
                        "mode": "minicheck",
                    }
                )
            else:
                lex = _lexical_support(claim, context)
                supported_flag = lex >= 0.5
                per.append({"claim": claim, "score": lex, "mode": "lexical"})
            if supported_flag:
                supported += 1
        ratio = supported / len(claims) if claims else 1.0
        return ClaimGrounderResult(
            supported_ratio=ratio,
            total_claims=len(claims),
            supported_claims=supported,
            per_claim=per,
        )
