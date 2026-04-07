"""OpenAI Agents shared-state decorators."""

from __future__ import annotations

from unittest.mock import MagicMock

from pulsetrace_openai_agents.context_decorators import enable_shared_state_tracking


def test_decorator_wraps_function() -> None:
    @enable_shared_state_tracking
    def my_handler(*, state: dict) -> dict:
        state["key"] = "value"
        return state

    mock_state: dict = {}
    result = my_handler(state=mock_state)
    assert result is not None
    assert result.get("key") == "value"


def test_context_write_tracked() -> None:
    from pulsetrace_openai_agents.context_decorators import _tracker_cache

    _tracker_cache.clear()
    exporter = MagicMock()

    @enable_shared_state_tracking(exporter=exporter)
    def my_handler(*, state: dict) -> dict:
        state["plan"] = "execute task"
        return state

    my_handler(state={})
    tracker = _tracker_cache[id(exporter)]
    evs = tracker.get_context_events()
    assert len(evs) >= 1
    assert any(e.event_type == "context_write" and e.context_key == "plan" for e in evs)
