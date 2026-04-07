"""Heuristic NER: flag capitalized entities in response missing from context."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class EntityDetectorResult:
    hallucinated_entities: list[str]


_MULTI = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b")
_SINGLE = re.compile(r"\b([A-Z][a-z]{2,})\b")


class EntityDetector:
    """
    Extracts simple proper-noun phrases from the response and flags those whose
    words do not co-occur in the context (case-insensitive).
    """

    def check(self, response: str, context: str) -> EntityDetectorResult:
        ctx = context.lower()
        found: set[str] = set()
        hallucinated: list[str] = []

        for m in _MULTI.finditer(response):
            phrase = m.group(1).strip()
            if phrase and phrase not in found:
                found.add(phrase)
                if phrase.lower() not in ctx:
                    # allow if all tokens appear
                    toks = phrase.split()
                    if not all(t.lower() in ctx for t in toks):
                        hallucinated.append(phrase)

        for m in _SINGLE.finditer(response):
            w = m.group(1)
            if w in found or len(w) < 3:
                continue
            # skip sentence-start common words
            if w.lower() in ("the", "this", "there", "when", "what", "where", "which"):
                continue
            if w not in found:
                found.add(w)
                if w.lower() not in ctx:
                    hallucinated.append(w)

        return EntityDetectorResult(hallucinated_entities=sorted(set(hallucinated)))
