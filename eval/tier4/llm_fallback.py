# eval/tier4/llm_fallback.py
"""
Tier 4 LLM fallback dispatcher — Phase 1 scaffolding.

Enabled only when:
  - PULSETRACE_EVAL_LLM_FALLBACK_KEY is set (non-empty)
  - PULSETRACE_EVAL_TIER_MAX >= 4

Full LLM dispatch implementation ships in Phase 2.
No marketing mention of Tier 4 in Phase 1 docs.
"""

from __future__ import annotations

import os

TIER4_TASK_WHITELIST: frozenset[str] = frozenset(
    [
        "open_ended_quality",
        "rubric_scoring",
        "mathematical_facts",
        "complex_reasoning",
    ]
)


class LLMFallbackDispatcher:
    """
    Tier 4 LLM fallback — opt-in only.
    Requires PULSETRACE_EVAL_LLM_FALLBACK_KEY to be set AND PULSETRACE_EVAL_TIER_MAX >= 4.
    Only fires for tasks in TIER4_TASK_WHITELIST.
    Phase 1: scaffolding only. Full release in Phase 2.
    """

    def __init__(self) -> None:
        self._api_key: str = os.getenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "")
        self._tier_max: int = int(os.getenv("PULSETRACE_EVAL_TIER_MAX", "2"))

    def is_enabled(self) -> bool:
        """Returns True only if both API key AND TIER_MAX >= 4 are set."""
        return bool(self._api_key) and self._tier_max >= 4

    def dispatch(self, task_type: str, context: dict[str, object]) -> dict[str, object] | None:
        """
        Dispatch a Tier 4 evaluation task.

        Returns None if disabled or task_type not in whitelist.
        Raises NotImplementedError for whitelisted tasks (Phase 2 will implement).
        """
        if not self.is_enabled():
            return None
        if task_type not in TIER4_TASK_WHITELIST:
            return None
        # Phase 1 scaffolding: actual LLM call implemented in Phase 2
        raise NotImplementedError(
            f"Tier 4 full implementation ships in Phase 2. "
            f"Task type '{task_type}' is whitelisted but not yet dispatched."
        )
