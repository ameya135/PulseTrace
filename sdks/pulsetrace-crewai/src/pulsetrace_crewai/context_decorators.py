"""Context decorators for CrewAI shared state tracking."""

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
    Decorator to enable shared state tracking for CrewAI task functions.

    Usage:
        @enable_shared_state_tracking
        def my_task(task: Task, context: Context) -> dict[str, Any]:
            context.write("key", "value")
            return context.read("key")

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

                # Wrap CrewAI task context if provided as second positional argument
                if len(args) > 1 and hasattr(args[1], "write"):
                    wrapped_context = _wrap_crewai_context(
                        args[1], context_tracker, "unknown"
                    )
                    args = (args[0], wrapped_context) + args[2:]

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
            from pulsetrace_core.exporter import OTLPHTTPExporter

            exporter = OTLPHTTPExporter(endpoint="http://localhost:4318/v1/traces")

        _tracker_cache[exporter_id] = ContextTracker(exporter, redact_callback, max_value_size_mb)

    return _tracker_cache[exporter_id]


def _wrap_crewai_context(
    context: Any,  # noqa: ANN401
    tracker: ContextTracker,
    agent_id: str = "unknown",
    span_id: UUID | None = None,
) -> Any:  # noqa: ANN401
    """Wrap CrewAI task context object to track context operations."""
    # Try to extract agent_id from context if available
    if agent_id == "unknown" and hasattr(context, "agent_id"):
        agent_id = getattr(context, "agent_id", "unknown")

    # Try to get agent_id from role attribute
    if agent_id == "unknown" and hasattr(context, "role"):
        agent_id = getattr(context, "role", "unknown")

    # Ensure we have a valid agent_id
    if agent_id is None:
        agent_id = "unknown"

    # If context has write/read methods, wrap it
    if hasattr(context, "write") and hasattr(context, "read"):
        return WrappedCrewAIContext(context, tracker, agent_id, span_id)

    # Otherwise return as-is
    return context


class WrappedCrewAIContext:
    """Wrapper for CrewAI task context objects with context operations."""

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
        """Track CrewAI context write operation."""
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
        """Track CrewAI context read operation."""
        # Call original read if available
        value = default
        found = False

        if hasattr(self._original, "read"):
            try:
                value = self._original.read(key, default)
                found = value is not default or hasattr(self._original, key)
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
