"""Context decorators for LangGraph shared state tracking."""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

from pulsetrace_core.context_tracker import ContextTracker
from pulsetrace_core.exporter import SpanExporter

logger = logging.getLogger(__name__)


# Track created context trackers by exporter for reuse
_tracker_cache: dict[int, ContextTracker] = {}


def enable_shared_state_tracking(
    func: Callable[..., Any] | None = None,
    *,
    exporter: SpanExporter | None = None,
    redact_callback: Callable[[Any], Any] | None = None,
    max_value_size_mb: int = 1,
) -> Callable[..., Any]:
    """
    Decorator to enable shared state tracking for LangGraph agent functions.

    Usage:
        @enable_shared_state_tracking
        def my_agent(context: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
            state["key"] = "value"
            return {"result": "success"}

    Args:
        func: The function to decorate (used when decorator is applied without arguments)
        exporter: SpanExporter instance for exporting context events
        redact_callback: Optional callback for custom redaction logic
        max_value_size_mb: Maximum size of context values to track in MB (default: 1)

    Returns:
        Decorated function that tracks context read/write operations
    """

    def decorator(f: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(f)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                # Get or create context tracker
                context_tracker = _get_or_create_tracker(
                    exporter, redact_callback, max_value_size_mb
                )

                # Wrap state dictionary if provided
                if "state" in kwargs:
                    wrapped_state = _wrap_context(
                        kwargs["state"], context_tracker, kwargs.get("context", {}), "unknown"
                    )
                    kwargs["state"] = wrapped_state

                # Execute original function
                return f(*args, **kwargs)
            except Exception as e:
                # Log tracking errors but don't break agent execution
                logger.error(f"Context tracking error: {e}", exc_info=True)
                # Re-raise the original exception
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
    """Get or create context tracker from exporter."""
    # Use exporter id for caching
    exporter_id = id(exporter) if exporter else id(None)

    if exporter_id not in _tracker_cache:
        # Create exporter if not provided
        if exporter is None:
            from pulsetrace_core.exporter import BatchExporter, OTLPHTTPExporter

            exporter = BatchExporter(OTLPHTTPExporter(endpoint="http://localhost:4318"))

        _tracker_cache[exporter_id] = ContextTracker(exporter, redact_callback, max_value_size_mb)

    return _tracker_cache[exporter_id]


def _wrap_context(
    context: Any,  # noqa: ANN401
    tracker: ContextTracker,
    parent_context: dict[str, Any] | None = None,
    agent_id: str | None = None,
    span_id: UUID | None = None,
) -> Any:  # noqa: ANN401
    """Wrap context object to track read/write operations."""
    # Try to extract agent_id from parent context
    if agent_id is None and parent_context:
        agent_id = parent_context.get("agent_id", "unknown")

    # Get agent_id from context if available
    if agent_id == "unknown" and hasattr(context, "agent_id"):
        agent_id = getattr(context, "agent_id", "unknown")

    # Ensure we have a valid agent_id
    if agent_id is None:
        agent_id = "unknown"

    # If context is already a dictionary, wrap it
    if isinstance(context, dict):
        return WrappedDictContext(context, tracker, agent_id, span_id)

    # If context has write/read methods, wrap it
    if hasattr(context, "write") and hasattr(context, "read"):
        return WrappedMethodContext(context, tracker, agent_id, span_id)

    # Otherwise return as-is
    return context


class WrappedDictContext:
    """Wrapper for dictionary-like context objects."""

    def __init__(
        self,
        original_context: dict[str, Any],
        tracker: ContextTracker,
        agent_id: str,
        span_id: UUID | None = None,
    ) -> None:
        self._original = original_context
        self._tracker = tracker
        self._agent_id = agent_id
        self._span_id = span_id or uuid4()

    def __getitem__(self, key: str) -> Any:  # noqa: ANN401
        """Track read operation."""
        value = self._original.get(key)
        found = value is not None

        # Track the read
        try:
            self._tracker.track_read(key, self._agent_id, found, self._span_id)
        except Exception as e:
            logger.error(f"Error tracking read for key '{key}': {e}", exc_info=True)

        if value is None and key not in self._original:
            raise KeyError(key)

        return value

    def __setitem__(self, key: str, value: Any) -> None:  # noqa: ANN401
        """Track write operation."""
        # Write to original context
        self._original[key] = value

        # Track the write
        try:
            self._tracker.track_write(key, value, self._agent_id, self._span_id)
        except Exception as e:
            logger.error(f"Error tracking write for key '{key}': {e}", exc_info=True)

    def get(self, key: str, default: Any = None) -> Any:  # noqa: ANN401
        """Get with default value."""
        value = self._original.get(key, default)
        found = value != default or key in self._original

        # Track the read
        try:
            self._tracker.track_read(key, self._agent_id, found, self._span_id)
        except Exception as e:
            logger.error(f"Error tracking get for key '{key}': {e}", exc_info=True)

        return value

    def keys(self) -> Any:  # noqa: ANN401
        """Return keys from original context."""
        return self._original.keys()

    def values(self) -> Any:  # noqa: ANN401
        """Return values from original context."""
        return self._original.values()

    def items(self) -> Any:  # noqa: ANN401
        """Return items from original context."""
        return self._original.items()

    def __contains__(self, key: str) -> bool:
        """Check if key exists."""
        return key in self._original

    def __len__(self) -> int:
        """Return length of context."""
        return len(self._original)


class WrappedMethodContext:
    """Wrapper for context objects with write/read methods."""

    def __init__(
        self,
        original_context: Any,  # noqa: ANN401
        tracker: ContextTracker,
        agent_id: str,
        span_id: UUID | None = None,
    ) -> None:
        self._original = original_context
        self._tracker = tracker
        self._agent_id = agent_id
        self._span_id = span_id or uuid4()

    def write(self, key: str, value: Any) -> None:  # noqa: ANN401
        """Track context write operation."""
        # Call original write if available
        if hasattr(self._original, "write"):
            try:
                self._original.write(key, value)
            except Exception as e:
                logger.error(f"Error calling original write: {e}", exc_info=True)
                # Continue with tracking even if original write fails

        # Track the write
        try:
            self._tracker.track_write(key, value, self._agent_id, self._span_id)
        except Exception as e:
            logger.error(f"Error tracking write for key '{key}': {e}", exc_info=True)

    def read(self, key: str, default: Any = None) -> Any:  # noqa: ANN401
        """Track context read operation."""
        # Call original read if available
        value = default
        found = False

        if hasattr(self._original, "read"):
            try:
                value = self._original.read(key, default)
                found = value is not default or key in self._original
            except Exception as e:
                logger.error(f"Error calling original read: {e}", exc_info=True)
                # Continue with tracking even if original read fails

        # Track the read
        try:
            self._tracker.track_read(key, self._agent_id, found, self._span_id)
        except Exception as e:
            logger.error(f"Error tracking read for key '{key}': {e}", exc_info=True)

        return value

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        """Proxy other attributes to original context."""
        return getattr(self._original, name)
