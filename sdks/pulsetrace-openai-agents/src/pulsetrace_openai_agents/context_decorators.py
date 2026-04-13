"""Shared-state tracking for OpenAI Agents SDK style dict state."""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

from pulsetrace_core.context_tracker import ContextTracker
from pulsetrace_core.exporter import SpanExporter

logger = logging.getLogger(__name__)

_tracker_cache: dict[int, ContextTracker] = {}


def enable_shared_state_tracking(
    func: Callable[..., Any] | None = None,
    *,
    exporter: SpanExporter | None = None,
    redact_callback: Callable[[Any], Any] | None = None,
    max_value_size_mb: int = 1,
) -> Callable[..., Any]:
    """
    Decorate a handler that receives ``state`` as a dict-like OpenAI Agents context.
    Tracks ``__setitem__`` / ``__getitem__`` / ``get`` as write/read operations.
    """

    def decorator(f: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(f)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                tracker = _get_or_create_tracker(exporter, redact_callback, max_value_size_mb)
                if "state" in kwargs and isinstance(kwargs["state"], dict):
                    kwargs["state"] = _wrap_dict_state(
                        kwargs["state"], tracker, kwargs.get("agent_id", "unknown")
                    )
                return f(*args, **kwargs)
            except Exception as e:
                logger.error("Context tracking error: %s", e, exc_info=True)
                raise

        return wrapper

    if func is None:
        return decorator
    return decorator(func)


def _get_or_create_tracker(
    exporter: SpanExporter | None,
    redact_callback: Callable[[Any], Any] | None,
    max_value_size_mb: int,
) -> ContextTracker:
    exporter_id = id(exporter) if exporter else id(None)
    if exporter_id not in _tracker_cache:
        if exporter is None:
            from pulsetrace_core.exporter import BatchExporter, OTLPHTTPExporter

            exporter = BatchExporter(OTLPHTTPExporter(endpoint="http://localhost:4318"))
        _tracker_cache[exporter_id] = ContextTracker(exporter, redact_callback, max_value_size_mb)
    return _tracker_cache[exporter_id]


class _WrappedOpenAIStateDict(dict[str, Any]):
    """Dict that tracks reads/writes for Memory Map."""

    def __init__(
        self,
        inner: dict[str, Any],
        tracker: ContextTracker,
        agent_id: str,
        span_id: UUID | None,
    ) -> None:
        super().__init__(inner)
        self._tracker = tracker
        self._agent_id = agent_id
        self._span_id = span_id or uuid4()

    def __setitem__(self, key: str, value: Any) -> None:  # noqa: ANN401
        super().__setitem__(key, value)
        try:
            self._tracker.track_write(key, value, self._agent_id, self._span_id)
        except Exception as e:
            logger.error("track_write failed: %s", e, exc_info=True)

    def __getitem__(self, key: str) -> Any:  # noqa: ANN401
        found = False
        try:
            v = super().__getitem__(key)
            found = True
        except KeyError:
            self._tracker.track_read(key, self._agent_id, False, self._span_id)
            raise
        try:
            self._tracker.track_read(key, self._agent_id, found, self._span_id)
        except Exception as e:
            logger.error("track_read failed: %s", e, exc_info=True)
        return v

    def get(self, key: str, default: Any = None) -> Any:  # type: ignore[override]  # noqa: ANN401
        found = key in self
        v = super().get(key, default)
        try:
            self._tracker.track_read(key, self._agent_id, found, self._span_id)
        except Exception as e:
            logger.error("track_read failed: %s", e, exc_info=True)
        return v


def _wrap_dict_state(
    state: dict[str, Any],
    tracker: ContextTracker,
    agent_id: str,
    span_id: UUID | None = None,
) -> dict[str, Any]:
    return _WrappedOpenAIStateDict(dict(state), tracker, agent_id, span_id)
