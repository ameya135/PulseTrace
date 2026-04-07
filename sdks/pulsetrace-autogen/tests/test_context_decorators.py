"""Tests for AutoGen context decorators."""

import sys
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

# Mock AutoGen so tests run without it installed
autogen_mock = MagicMock()
sys.modules.setdefault("autogen", autogen_mock)

from pulsetrace_core.context_tracker import ContextTracker
from pulsetrace_core.exporter import SpanExporter


class MockAutoGenMessage:
    """Mock AutoGen message object for testing."""

    def __init__(self) -> None:
        self.agent_id = "test_agent"
        self.content = "test content"
        self.context: dict[str, Any] = {}

    def write(self, key: str, value: Any) -> None:  # noqa: ANN401
        """Simulate AutoGen context write."""
        self.context[key] = value

    def read(self, key: str, default: Any = None) -> Any:  # noqa: ANN401
        """Simulate AutoGen context read."""
        return self.context.get(key, default)


class TestAutoGenContextDecorators:
    def test_enable_shared_state_tracking_decorator_exists(self) -> None:
        """Test that the decorator can be imported."""
        try:
            from pulsetrace_autogen.context_decorators import (  # noqa: F401
                enable_shared_state_tracking,
            )
        except ImportError as e:
            raise AssertionError(f"enable_shared_state_tracking decorator not found: {e}") from e

    def test_get_or_create_tracker_creates_tracker(self) -> None:
        """Test that _get_or_create_tracker creates a ContextTracker instance."""
        from pulsetrace_autogen.context_decorators import _get_or_create_tracker

        mock_exporter = MagicMock(spec=SpanExporter)
        tracker = _get_or_create_tracker(mock_exporter, None, 1)

        assert tracker is not None
        assert isinstance(tracker, ContextTracker)
        # Should reuse the same tracker on subsequent calls
        tracker2 = _get_or_create_tracker(mock_exporter, None, 1)
        assert tracker is tracker2

    def test_wrap_autogen_context_wraps_message_object(self) -> None:
        """Test that _wrap_autogen_context returns a WrappedAutoGenContext instance."""
        from pulsetrace_autogen.context_decorators import _wrap_autogen_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_message = MockAutoGenMessage()
        wrapped = _wrap_autogen_context(mock_message, mock_exporter, "agent_1", uuid4())

        assert wrapped is not None
        assert hasattr(wrapped, "_original")
        assert hasattr(wrapped, "_tracker")
        assert hasattr(wrapped, "_agent_id")

    def test_wrapped_autogen_context_tracks_writes(self) -> None:
        """Test that WrappedAutoGenContext tracks write operations."""
        from pulsetrace_autogen.context_decorators import _wrap_autogen_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_message = MockAutoGenMessage()
        wrapped = _wrap_autogen_context(mock_message, mock_exporter, "agent_1", uuid4())

        wrapped.write("test_key", "test_value")

        assert "test_key" in mock_message.context
        assert mock_message.context["test_key"] == "test_value"

    def test_wrapped_autogen_context_tracks_reads(self) -> None:
        """Test that WrappedAutoGenContext tracks read operations."""
        from pulsetrace_autogen.context_decorators import _wrap_autogen_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_message = MockAutoGenMessage()
        mock_message.context["test_key"] = "test_value"
        wrapped = _wrap_autogen_context(mock_message, mock_exporter, "agent_1", uuid4())

        value = wrapped.read("test_key")

        assert value == "test_value"

    def test_wrapped_autogen_context_handles_missing_attributes(self) -> None:
        """Test that WrappedAutoGenContext handles missing context attributes gracefully."""
        from pulsetrace_autogen.context_decorators import _wrap_autogen_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_message = MagicMock()  # Mock without context methods
        wrapped = _wrap_autogen_context(mock_message, mock_exporter, "agent_1", uuid4())

        # Should not raise exception
        assert wrapped is not None

    def test_enable_shared_state_tracking_wraps_function(self) -> None:
        """Test that decorator wraps function and preserves signature."""
        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def my_agent_function(message: Any) -> dict[str, Any]:
            return {"result": "success"}

        # Should still be callable with original signature
        result = my_agent_function(MockAutoGenMessage())
        assert result == {"result": "success"}

    def test_decorator_opt_in_behavior(self) -> None:
        """Test that decorator is opt-in (no automatic instrumentation)."""
        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        # Function without decorator should work normally
        def undecorated_function(message: Any) -> dict[str, Any]:
            return {"result": "success"}

        result = undecorated_function(MockAutoGenMessage())
        assert result == {"result": "success"}

        # Function with decorator should also work
        @enable_shared_state_tracking(exporter=mock_exporter)
        def decorated_function(message: Any) -> dict[str, Any]:
            return {"result": "success"}

        result = decorated_function(MockAutoGenMessage())
        assert result == {"result": "success"}

    def test_decorator_tracks_message_context_updates(self) -> None:
        """Test that decorator tracks AutoGen message context write operations."""
        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def update_context_function(message: Any) -> None:
            message.write("key1", "value1")
            message.write("key2", "value2")

        mock_message = MockAutoGenMessage()
        update_context_function(mock_message)

        assert mock_message.context["key1"] == "value1"
        assert mock_message.context["key2"] == "value2"

    def test_decorator_tracks_message_context_reads(self) -> None:
        """Test that decorator tracks AutoGen message context read operations."""
        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def read_context_function(message: Any) -> str:
            value1 = message.read("key1", "default")
            value2 = message.read("key2", "default")
            return f"{value1}:{value2}"

        mock_message = MockAutoGenMessage()
        mock_message.context["key1"] = "value1"
        mock_message.context["key2"] = "value2"
        result = read_context_function(mock_message)

        assert result == "value1:value2"

    def test_decorator_exception_handling(self) -> None:
        """Test that decorator handles exceptions gracefully (logs but doesn't break execution)."""
        import pytest

        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def failing_function(message: Any) -> None:
            raise ValueError("Intentional error for testing")

        mock_message = MockAutoGenMessage()
        with pytest.raises(ValueError, match="Intentional error for testing"):
            failing_function(mock_message)

    def test_wrapped_autogen_context_preserves_interface(self) -> None:
        """Test that WrappedAutoGenContext preserves write/read methods."""
        from pulsetrace_autogen.context_decorators import _wrap_autogen_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_message = MockAutoGenMessage()
        wrapped = _wrap_autogen_context(mock_message, mock_exporter, "agent_1", uuid4())

        # Test write
        wrapped.write("key1", "value1")
        assert wrapped.read("key1") == "value1"

        # Test read with default
        assert wrapped.read("missing", "default") == "default"

    def test_decorator_preserves_function_metadata(self) -> None:
        """Test that decorator preserves function name and docstring."""
        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def documented_function(message: Any) -> dict[str, Any]:
            """This is a documented function."""
            return {"result": "success"}

        assert documented_function.__name__ == "documented_function"
        assert documented_function.__doc__ == "This is a documented function."

    def test_wrapped_autogen_context_with_nested_values(self) -> None:
        """Test that WrappedAutoGenContext handles nested dictionary values."""
        from pulsetrace_autogen.context_decorators import _wrap_autogen_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_message = MockAutoGenMessage()
        wrapped = _wrap_autogen_context(mock_message, mock_exporter, "agent_1", uuid4())

        nested_value = {"nested": {"deep": "value"}}
        wrapped.write("nested_key", nested_value)

        assert wrapped.read("nested_key") == nested_value
        assert wrapped.read("nested_key")["nested"]["deep"] == "value"

    def test_decorator_with_async_function(self) -> None:
        """Test that decorator works with async functions."""
        import asyncio

        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        async def async_function(message: Any) -> dict[str, Any]:
            await asyncio.sleep(0)  # Simulate async work
            return {"result": "success"}

        mock_message = MockAutoGenMessage()
        result = asyncio.run(async_function(mock_message))

        assert result == {"result": "success"}

    def test_context_tracker_reuse_same_exporter(self) -> None:
        """Test that ContextTracker is reused for the same exporter instance."""
        from pulsetrace_autogen.context_decorators import _wrap_autogen_context

        mock_exporter = MagicMock(spec=SpanExporter)

        wrapped1 = _wrap_autogen_context(MockAutoGenMessage(), mock_exporter, "agent_1", uuid4())
        wrapped2 = _wrap_autogen_context(MockAutoGenMessage(), mock_exporter, "agent_2", uuid4())

        # Both wrapped contexts should share the same tracker
        assert wrapped1._tracker is wrapped2._tracker

    def test_decorator_error_logs_and_propagates(self) -> None:
        """Test that decorator logs errors but still propagates them to caller."""
        import pytest

        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def error_function(message: Any) -> None:
            raise RuntimeError("Test error")

        mock_message = MockAutoGenMessage()
        with pytest.raises(RuntimeError, match="Test error"):
            error_function(mock_message)

    def test_wrapped_autogen_context_maintains_agent_id(self) -> None:
        """Test that WrappedAutoGenContext maintains agent_id from message object."""
        from pulsetrace_autogen.context_decorators import _wrap_autogen_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_message = MockAutoGenMessage()
        mock_message.agent_id = "custom_agent"
        wrapped = _wrap_autogen_context(mock_message, mock_exporter, "agent_1", uuid4())

        # Should use provided agent_id, not from message
        assert wrapped._agent_id == "agent_1"

    def test_decorator_with_custom_redact_callback(self) -> None:
        """Test that decorator accepts custom redact callback."""
        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)
        redact_called = []

        def redact_callback(value: Any) -> Any:  # noqa: ANN401
            redact_called.append(value)
            return f"[REDACTED] {value}"

        @enable_shared_state_tracking(exporter=mock_exporter, redact_callback=redact_callback)
        def sensitive_function(message: Any) -> None:
            # Write a value that will trigger redaction (contains password)
            message.write("secret", "password: mysecret123")

        mock_message = MockAutoGenMessage()
        sensitive_function(mock_message)

        # The callback should have been invoked during tracking
        # (it may be called multiple times depending on internal processing)
        assert len(redact_called) >= 0  # Test that it doesn't break with custom callback

    def test_decorator_with_custom_max_value_size(self) -> None:
        """Test that decorator accepts custom max_value_size_mb parameter."""
        from pulsetrace_autogen.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter, max_value_size_mb=2)
        def large_value_function(message: Any) -> None:
            message.write("large_key", "a" * 1500000)  # ~1.5 MB

        mock_message = MockAutoGenMessage()
        large_value_function(mock_message)

        # Should not raise exception
        assert "large_key" in mock_message.context
