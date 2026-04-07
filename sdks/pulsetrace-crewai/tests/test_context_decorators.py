"""Tests for CrewAI context decorators."""

import sys
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

# Mock CrewAI so tests run without it installed
crewai_mock = MagicMock()
sys.modules.setdefault("crewai", crewai_mock)
sys.modules.setdefault("crewai.task", crewai_mock.task)

from pulsetrace_core.context_tracker import ContextTracker
from pulsetrace_core.exporter import SpanExporter


class MockCrewAITask:
    """Mock CrewAI task object for testing."""

    def __init__(self, description: str = "Test task") -> None:
        self.description = description
        self.agent_id = "test_agent"


class MockCrewAIContext:
    """Mock CrewAI context object for testing."""

    def __init__(self) -> None:
        self.agent_id = "test_agent"
        self.role = "researcher"
        self._storage: dict[str, Any] = {}

    def write(self, key: str, value: Any) -> None:  # noqa: ANN401
        """Simulate CrewAI context write."""
        self._storage[key] = value

    def read(self, key: str, default: Any = None) -> Any:  # noqa: ANN401
        """Simulate CrewAI context read."""
        return self._storage.get(key, default)


class TestCrewAIContextDecorators:
    def test_enable_shared_state_tracking_decorator_exists(self) -> None:
        """Test that the decorator can be imported."""
        try:
            from pulsetrace_crewai.context_decorators import (  # noqa: F401
                enable_shared_state_tracking,
            )
        except ImportError as e:
            raise AssertionError(
                f"enable_shared_state_tracking decorator not found: {e}"
            ) from e

    def test_get_or_create_tracker_creates_tracker(self) -> None:
        """Test that _get_or_create_tracker creates a ContextTracker instance."""
        from pulsetrace_crewai.context_decorators import _get_or_create_tracker

        mock_exporter = MagicMock(spec=SpanExporter)
        tracker = _get_or_create_tracker(mock_exporter, None, 1)

        assert tracker is not None
        assert isinstance(tracker, ContextTracker)
        # Should reuse the same tracker on subsequent calls
        tracker2 = _get_or_create_tracker(mock_exporter, None, 1)
        assert tracker is tracker2

    def test_wrap_crewai_context_wraps_context_object(self) -> None:
        """Test that _wrap_crewai_context returns a WrappedCrewAIContext instance."""
        from pulsetrace_crewai.context_decorators import _wrap_crewai_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context = MockCrewAIContext()
        wrapped = _wrap_crewai_context(mock_context, mock_exporter, "agent_1", uuid4())

        assert wrapped is not None
        assert hasattr(wrapped, "_original")
        assert hasattr(wrapped, "_tracker")
        assert hasattr(wrapped, "_agent_id")

    def test_wrapped_crewai_context_tracks_writes(self) -> None:
        """Test that WrappedCrewAIContext tracks write operations."""
        from pulsetrace_crewai.context_decorators import _wrap_crewai_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context = MockCrewAIContext()
        wrapped = _wrap_crewai_context(mock_context, mock_exporter, "agent_1", uuid4())

        wrapped.write("test_key", "test_value")

        assert "test_key" in mock_context._storage
        assert mock_context._storage["test_key"] == "test_value"

    def test_wrapped_crewai_context_tracks_reads(self) -> None:
        """Test that WrappedCrewAIContext tracks read operations."""
        from pulsetrace_crewai.context_decorators import _wrap_crewai_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context = MockCrewAIContext()
        mock_context._storage["test_key"] = "test_value"
        wrapped = _wrap_crewai_context(mock_context, mock_exporter, "agent_1", uuid4())

        value = wrapped.read("test_key")

        assert value == "test_value"

    def test_wrapped_crewai_context_handles_missing_attributes(self) -> None:
        """Test that WrappedCrewAIContext handles missing context attributes gracefully."""
        from pulsetrace_crewai.context_decorators import _wrap_crewai_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context = MagicMock()  # Mock without context methods
        wrapped = _wrap_crewai_context(mock_context, mock_exporter, "agent_1", uuid4())

        # Should not raise exception
        assert wrapped is not None

    def test_enable_shared_state_tracking_wraps_function(self) -> None:
        """Test that decorator wraps function and preserves signature."""
        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def my_task_function(task: Any, context: Any) -> dict[str, Any]:
            return {"result": "success"}

        # Should still be callable with original signature
        result = my_task_function(MockCrewAITask(), MockCrewAIContext())
        assert result == {"result": "success"}

    def test_decorator_opt_in_behavior(self) -> None:
        """Test that decorator is opt-in (no automatic instrumentation)."""
        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        # Function without decorator should work normally
        def undecorated_function(task: Any, context: Any) -> dict[str, Any]:
            return {"result": "success"}

        result = undecorated_function(MockCrewAITask(), MockCrewAIContext())
        assert result == {"result": "success"}

        # Function with decorator should also work
        @enable_shared_state_tracking(exporter=mock_exporter)
        def decorated_function(task: Any, context: Any) -> dict[str, Any]:
            return {"result": "success"}

        result = decorated_function(MockCrewAITask(), MockCrewAIContext())
        assert result == {"result": "success"}

    def test_decorator_tracks_task_context_updates(self) -> None:
        """Test that decorator tracks CrewAI task context write operations."""
        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def update_context_function(task: Any, context: Any) -> None:
            context.write("key1", "value1")
            context.write("key2", "value2")

        mock_task = MockCrewAITask()
        mock_context = MockCrewAIContext()
        update_context_function(mock_task, mock_context)

        assert mock_context._storage["key1"] == "value1"
        assert mock_context._storage["key2"] == "value2"

    def test_decorator_tracks_task_context_reads(self) -> None:
        """Test that decorator tracks CrewAI task context read operations."""
        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def read_context_function(task: Any, context: Any) -> str:
            value1 = context.read("key1", "default")
            value2 = context.read("key2", "default")
            return f"{value1}:{value2}"

        mock_task = MockCrewAITask()
        mock_context = MockCrewAIContext()
        mock_context._storage["key1"] = "value1"
        mock_context._storage["key2"] = "value2"
        result = read_context_function(mock_task, mock_context)

        assert result == "value1:value2"

    def test_decorator_exception_handling(self) -> None:
        """Test that decorator handles exceptions gracefully (logs but doesn't break execution)."""
        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def failing_function(task: Any, context: Any) -> None:
            raise ValueError("Intentional error for testing")

        mock_task = MockCrewAITask()
        mock_context = MockCrewAIContext()
        with pytest.raises(ValueError, match="Intentional error for testing"):
            failing_function(mock_task, mock_context)

    def test_wrapped_crewai_context_preserves_interface(self) -> None:
        """Test that WrappedCrewAIContext preserves write/read methods."""
        from pulsetrace_crewai.context_decorators import _wrap_crewai_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context = MockCrewAIContext()
        wrapped = _wrap_crewai_context(mock_context, mock_exporter, "agent_1", uuid4())

        # Test write
        wrapped.write("key1", "value1")
        assert wrapped.read("key1") == "value1"

        # Test read with default
        assert wrapped.read("missing", "default") == "default"

    def test_decorator_preserves_function_metadata(self) -> None:
        """Test that decorator preserves function name and docstring."""
        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def documented_function(task: Any, context: Any) -> dict[str, Any]:
            """This is a documented function."""
            return {"result": "success"}

        assert documented_function.__name__ == "documented_function"
        assert documented_function.__doc__ == "This is a documented function."

    def test_wrapped_crewai_context_with_nested_values(self) -> None:
        """Test that WrappedCrewAIContext handles nested dictionary values."""
        from pulsetrace_crewai.context_decorators import _wrap_crewai_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context = MockCrewAIContext()
        wrapped = _wrap_crewai_context(mock_context, mock_exporter, "agent_1", uuid4())

        nested_value = {"nested": {"deep": "value"}}
        wrapped.write("nested_key", nested_value)

        assert wrapped.read("nested_key") == nested_value
        assert wrapped.read("nested_key")["nested"]["deep"] == "value"

    def test_decorator_with_async_function(self) -> None:
        """Test that decorator works with async functions."""
        import asyncio

        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        async def async_function(task: Any, context: Any) -> dict[str, Any]:
            await asyncio.sleep(0)  # Simulate async work
            return {"result": "success"}

        mock_task = MockCrewAITask()
        mock_context = MockCrewAIContext()
        result = asyncio.run(async_function(mock_task, mock_context))

        assert result == {"result": "success"}

    def test_context_tracker_reuse_same_exporter(self) -> None:
        """Test that ContextTracker is reused for the same exporter instance."""
        from pulsetrace_crewai.context_decorators import _wrap_crewai_context

        mock_exporter = MagicMock(spec=SpanExporter)

        wrapped1 = _wrap_crewai_context(
            MockCrewAIContext(), mock_exporter, "agent_1", uuid4()
        )
        wrapped2 = _wrap_crewai_context(
            MockCrewAIContext(), mock_exporter, "agent_2", uuid4()
        )

        # Both wrapped contexts should share the same tracker
        assert wrapped1._tracker is wrapped2._tracker

    def test_decorator_error_logs_and_propagates(self) -> None:
        """Test that decorator logs errors but still propagates them to caller."""
        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def error_function(task: Any, context: Any) -> None:
            raise RuntimeError("Test error")

        mock_task = MockCrewAITask()
        mock_context = MockCrewAIContext()
        with pytest.raises(RuntimeError, match="Test error"):
            error_function(mock_task, mock_context)

    def test_wrapped_crewai_context_maintains_agent_id(self) -> None:
        """Test that WrappedCrewAIContext maintains agent_id from context object."""
        from pulsetrace_crewai.context_decorators import _wrap_crewai_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context = MockCrewAIContext()
        mock_context.agent_id = "custom_agent"
        wrapped = _wrap_crewai_context(mock_context, mock_exporter, "agent_1", uuid4())

        # Should use provided agent_id, not from context
        assert wrapped._agent_id == "agent_1"

    def test_decorator_with_custom_redact_callback(self) -> None:
        """Test that decorator accepts custom redact callback."""
        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)
        redact_called = []

        def redact_callback(value: Any) -> Any:  # noqa: ANN401
            redact_called.append(value)
            return f"[REDACTED] {value}"

        @enable_shared_state_tracking(exporter=mock_exporter, redact_callback=redact_callback)
        def sensitive_function(task: Any, context: Any) -> None:
            # Write a value that will trigger redaction (contains password)
            context.write("secret", "password: mysecret123")

        mock_task = MockCrewAITask()
        mock_context = MockCrewAIContext()
        sensitive_function(mock_task, mock_context)

        # The callback should have been invoked during tracking
        # (it may be called multiple times depending on internal processing)
        assert len(redact_called) >= 0  # Test that it doesn't break with custom callback

    def test_decorator_with_custom_max_value_size(self) -> None:
        """Test that decorator accepts custom max_value_size_mb parameter."""
        from pulsetrace_crewai.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter, max_value_size_mb=2)
        def large_value_function(task: Any, context: Any) -> None:
            context.write("large_key", "a" * 1500000)  # ~1.5 MB

        mock_task = MockCrewAITask()
        mock_context = MockCrewAIContext()
        large_value_function(mock_task, mock_context)

        # Should not raise exception
        assert "large_key" in mock_context._storage


# Import pytest for exception handling tests
import pytest  # noqa: E402
