from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pulsetrace_core.models import EvaluationResult, Span

logger = logging.getLogger(__name__)


class EvalPipeline:
    """
    Tier orchestrator: runs Tier 1 always, escalates to Tier 2 when inconclusive.
    Tier 3 and 4 are Phase 2 features.
    """

    def __init__(self) -> None:
        from eval.tier1.isolation_forest import IsolationForestEvaluator
        from eval.tier1.schema_validator import SchemaValidator
        from eval.tier1.token_stats import TokenStatsEvaluator

        self._schema_validator = SchemaValidator()
        self._token_stats = TokenStatsEvaluator()
        self._isolation_forest = IsolationForestEvaluator()

    def evaluate(self, span: Span) -> list[EvaluationResult]:
        """Run all Tier 1 evaluators and return results."""
        results = []

        # Schema validation
        schema_result = self._schema_validator.evaluate(span)
        results.append(schema_result)

        # Token stats
        token_result = self._token_stats.evaluate(span)
        results.append(token_result)

        # Update isolation forest
        self._isolation_forest.fit_one(
            {
                "cost": float(span.cost_usd or 0.0),
                "tokens": float((span.input_tokens or 0) + (span.output_tokens or 0)),
                "duration": float(span.duration_ms or 0.0),
            }
        )
        forest_result = self._isolation_forest.evaluate(span)
        results.append(forest_result)

        return results
