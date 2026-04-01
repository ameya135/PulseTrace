import os

import pytest


def test_tier4_disabled_when_no_key_set() -> None:
    """When PULSETRACE_EVAL_LLM_FALLBACK_KEY is unset, Tier 4 never fires."""
    os.environ.pop("PULSETRACE_EVAL_LLM_FALLBACK_KEY", None)
    # Reset TIER_MAX too
    os.environ.pop("PULSETRACE_EVAL_TIER_MAX", None)
    import importlib

    import eval.tier4.llm_fallback as mod

    importlib.reload(mod)
    dispatcher = mod.LLMFallbackDispatcher()
    assert dispatcher.is_enabled() is False


def test_tier4_disabled_when_key_set_but_tier_max_too_low(monkeypatch: pytest.MonkeyPatch) -> None:
    """TIER_MAX must be >= 4 even with a key present."""
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "2")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    assert dispatcher.is_enabled() is False


def test_tier4_enabled_when_key_and_tier_max_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "4")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    assert dispatcher.is_enabled() is True


def test_tier4_task_whitelist() -> None:
    from eval.tier4.llm_fallback import TIER4_TASK_WHITELIST

    assert "open_ended_quality" in TIER4_TASK_WHITELIST
    assert "rubric_scoring" in TIER4_TASK_WHITELIST
    assert "mathematical_facts" in TIER4_TASK_WHITELIST
    assert "complex_reasoning" in TIER4_TASK_WHITELIST


def test_tier4_dispatch_returns_none_when_disabled() -> None:
    """dispatch() returns None (no error) when disabled."""
    os.environ.pop("PULSETRACE_EVAL_LLM_FALLBACK_KEY", None)
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    result = dispatcher.dispatch("open_ended_quality", {"text": "hello"})
    assert result is None


def test_tier4_dispatch_returns_none_for_unlisted_task(monkeypatch: pytest.MonkeyPatch) -> None:
    """dispatch() returns None for tasks not in whitelist, even when enabled."""
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "4")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    result = dispatcher.dispatch("schema_validation", {"text": "hello"})
    assert result is None


def test_tier4_dispatch_raises_not_implemented_for_whitelisted_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Phase 1: whitelisted task raises NotImplementedError (full impl in Phase 2)."""
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    monkeypatch.setenv("PULSETRACE_EVAL_TIER_MAX", "4")
    import importlib

    from eval.tier4 import llm_fallback

    importlib.reload(llm_fallback)
    dispatcher = llm_fallback.LLMFallbackDispatcher()
    with pytest.raises(NotImplementedError, match="Phase 2"):
        dispatcher.dispatch("open_ended_quality", {"text": "Is this answer correct?"})
