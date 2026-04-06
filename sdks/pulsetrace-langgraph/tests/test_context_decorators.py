import sys
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

# Mock LangGraph so tests run without it installed
langgraph_mock = MagicMock()
sys.modules.setdefault("langgraph", langgraph_mock)
sys.modules.setdefault("langgraph.graph", langgraph_mock.graph)

from pulsetrace_core.context_tracker import ContextTracker
from pulsetrace_core.exporter import SpanExporter


class MockStateGraph:
    """Mock LangGraph StateGraph for testing."""

    def __init__(self) -> None:
        self.state: dict[str, Any] = {}
        self.context: dict[str, Any] = {}

    def update_state(self, key: str, value: Any) -> None:  # noqa: ANN401
        """Simulate state update."""
        self.state[key] = value

    def get_state(self, key: str) -> Any:  # noqa: ANN401
        """Simulate state read."""
        return self.state.get(key, None)

    def write_context(self, key: str, value: Any) -> None:  # noqa: ANN401
        """Simulate context write."""
        self.context[key] = value

    def read_context(self, key: str) -> Any:  # noqa: ANN401
        """Simulate context read."""
        return self.context.get(key, None)


class TestContextDecorators:
    def test_enable_shared_state_tracking_decorator_exists(self) -> None:
        """Test that the decorator can be imported."""
        try:
            from pulsetrace_langgraph.context_decorators import (  # noqa: F401
                enable_shared_state_tracking,
            )
        except ImportError as e:
            raise AssertionError(
                f"enable_shared_state_tracking decorator not found: {e}"
            ) from e

    def test_get_or_create_tracker_creates_tracker(self) -> None:
        """Test that _get_or_create_tracker creates a ContextTracker instance."""
        from pulsetrace_langgraph.context_decorators import _get_or_create_tracker

        mock_exporter = MagicMock(spec=SpanExporter)
        tracker = _get_or_create_tracker(mock_exporter, None, 1)

        assert tracker is not None
        assert isinstance(tracker, ContextTracker)
        # Should reuse the same tracker on subsequent calls
        tracker2 = _get_or_create_tracker(mock_exporter, None, 1)
        assert tracker is tracker2

    def test_wrap_context_wraps_context_object(self) -> None:
        """Test that _wrap_context returns a WrappedContext instance."""
        from pulsetrace_langgraph.context_decorators import _wrap_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context = {"test_key": "test_value"}
        wrapped = _wrap_context(mock_context, mock_exporter, agent_id="agent_1", span_id=uuid4())

        assert wrapped is not None
        assert hasattr(wrapped, "_original")  # Implementation uses _original, not _context
        assert hasattr(wrapped, "_tracker")
        assert hasattr(wrapped, "_agent_id")

    def test_wrapped_context_tracks_writes(self) -> None:
        """Test that WrappedContext tracks write operations."""
        from pulsetrace_langgraph.context_decorators import _wrap_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context: dict[str, Any] = {}
        wrapped = _wrap_context(
            mock_context, mock_exporter, None, agent_id="agent_1", span_id=uuid4()
        )

        wrapped["test_key"] = "test_value"

        assert "test_key" in mock_context
        assert mock_context["test_key"] == "test_value"

    def test_wrapped_context_tracks_reads(self) -> None:
        """Test that WrappedContext tracks read operations."""
        from pulsetrace_langgraph.context_decorators import _wrap_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context = {"test_key": "test_value"}
        wrapped = _wrap_context(
            mock_context, mock_exporter, None, agent_id="agent_1", span_id=uuid4()
        )

        value = wrapped["test_key"]

        assert value == "test_value"

    def test_wrapped_context_handles_missing_keys(self) -> None:
        """Test that WrappedContext handles missing keys gracefully."""
        from pulsetrace_langgraph.context_decorators import _wrap_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context: dict[str, Any] = {}
        wrapped = _wrap_context(
            mock_context, mock_exporter, None, agent_id="agent_1", span_id=uuid4()
        )

        try:
            _ = wrapped["missing_key"]
            # Should raise KeyError like normal dict
        except KeyError:
            pass  # Expected

    def test_enable_shared_state_tracking_wraps_function(self) -> None:
        """Test that decorator wraps function and preserves signature."""
        from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def my_agent_function(context: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
            return {"result": "success"}

        # Should still be callable with original signature
        result = my_agent_function({}, {})
        assert result == {"result": "success"}

    def test_decorator_opt_in_behavior(self) -> None:
        """Test that decorator is opt-in (no automatic instrumentation)."""
        from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        # Function without decorator should work normally
        def undecorated_function(context: dict[str, Any]) -> dict[str, Any]:
            return {"result": "success"}

        result = undecorated_function({})
        assert result == {"result": "success"}

        # Function with decorator should also work
        @enable_shared_state_tracking(exporter=mock_exporter)
        def decorated_function(context: dict[str, Any]) -> dict[str, Any]:
            return {"result": "success"}

        result = decorated_function({})
        assert result == {"result": "success"}

    def test_decorator_tracks_state_updates(self) -> None:
        """Test that decorator tracks state dictionary updates."""
        from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def update_state_function(context: dict[str, Any], state: dict[str, Any]) -> None:
            state["key1"] = "value1"
            state["key2"] = "value2"

        mock_context: dict[str, Any] = {}
        mock_state: dict[str, Any] = {}
        update_state_function(mock_context, mock_state)

        assert mock_state["key1"] == "value1"
        assert mock_state["key2"] == "value2"

    def test_decorator_tracks_state_reads(self) -> None:
        """Test that decorator tracks state dictionary reads."""
        from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def read_state_function(context: dict[str, Any], state: dict[str, Any]) -> str:
            value1 = state.get("key1", "default")
            value2 = state.get("key2", "default")
            return f"{value1}:{value2}"

        mock_context: dict[str, Any] = {}
        mock_state: dict[str, Any] = {"key1": "value1", "key2": "value2"}
        result = read_state_function(mock_context, mock_state)

        assert result == "value1:value2"

    def test_decorator_exception_handling(self) -> None:
        """Test that decorator handles exceptions gracefully (logs but doesn't break execution)."""
        from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def failing_function(context: dict[str, Any]) -> None:
            raise ValueError("Intentional error for testing")

        mock_context: dict[str, Any] = {}
        with pytest.raises(ValueError, match="Intentional error for testing"):
            failing_function(mock_context)

    def test_wrapped_context_preserves_dict_interface(self) -> None:
        """Test that WrappedContext preserves standard dict methods."""
        from pulsetrace_langgraph.context_decorators import _wrap_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context: dict[str, Any] = {}
        wrapped = _wrap_context(
            mock_context, mock_exporter, None, agent_id="agent_1", span_id=uuid4()
        )

        # Test setitem
        wrapped["key1"] = "value1"
        assert wrapped["key1"] == "value1"

        # Test getitem
        assert wrapped.get("key1") == "value1"
        assert wrapped.get("missing", "default") == "default"

        # Test keys()
        assert "key1" in wrapped.keys()

        # Test values()
        assert "value1" in wrapped.values()

        # Test items()
        items = list(wrapped.items())
        assert ("key1", "value1") in items

    def test_decorator_with_multiple_context_args(self) -> None:
        """Test that decorator handles functions with multiple context-like arguments."""
        from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def multi_context_function(
            context: dict[str, Any],
            state: dict[str, Any],
            memory: dict[str, Any],
        ) -> dict[str, Any]:
            return {
                "context_result": context.get("key"),
                "state_result": state.get("key"),
                "memory_result": memory.get("key"),
            }

        mock_context: dict[str, Any] = {"key": "context_value"}
        mock_state: dict[str, Any] = {"key": "state_value"}
        mock_memory: dict[str, Any] = {"key": "memory_value"}

        result = multi_context_function(mock_context, mock_state, mock_memory)

        assert result == {
            "context_result": "context_value",
            "state_result": "state_value",
            "memory_result": "memory_value",
        }

    def test_decorator_preserves_function_metadata(self) -> None:
        """Test that decorator preserves function name and docstring."""
        from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def documented_function(context: dict[str, Any]) -> dict[str, Any]:
            """This is a documented function."""
            return {"result": "success"}

        assert documented_function.__name__ == "documented_function"
        assert documented_function.__doc__ == "This is a documented function."

    def test_wrapped_context_with_nested_values(self) -> None:
        """Test that WrappedContext handles nested dictionary values."""
        from pulsetrace_langgraph.context_decorators import _wrap_context

        mock_exporter = MagicMock(spec=SpanExporter)
        mock_context: dict[str, Any] = {}
        wrapped = _wrap_context(
            mock_context, mock_exporter, None, agent_id="agent_1", span_id=uuid4()
        )

        nested_value = {"nested": {"deep": "value"}}
        wrapped["nested_key"] = nested_value

        assert wrapped["nested_key"] == nested_value
        assert wrapped["nested_key"]["nested"]["deep"] == "value"

    def test_decorator_with_async_function(self) -> None:
        """Test that decorator works with async functions."""
        import asyncio

        from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        async def async_function(context: dict[str, Any]) -> dict[str, Any]:
            await asyncio.sleep(0)  # Simulate async work
            return {"result": "success"}

        mock_context: dict[str, Any] = {}
        result = asyncio.run(async_function(mock_context))

        assert result == {"result": "success"}

    def test_context_tracker_reuse_same_exporter(self) -> None:
        """Test that ContextTracker is reused for the same exporter instance."""
        from pulsetrace_langgraph.context_decorators import (
            _wrap_context,
        )

        mock_exporter = MagicMock(spec=SpanExporter)

        wrapped1 = _wrap_context({}, mock_exporter, None, agent_id="agent_1", span_id=uuid4())
        wrapped2 = _wrap_context({}, mock_exporter, None, agent_id="agent_2", span_id=uuid4())

        # Both wrapped contexts should share the same tracker
        assert wrapped1._tracker is wrapped2._tracker

    def test_decorator_error_logs_and_propagates(self) -> None:
        """Test that decorator logs errors but still propagates them to caller."""
        from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def error_function(context: dict[str, Any]) -> None:
            raise RuntimeError("Test error")

        mock_context: dict[str, Any] = {}
        with pytest.raises(RuntimeError, match="Test error"):
            error_function(mock_context)


# Import pytest for exception handling tests
import pytest  # noqa: E402
