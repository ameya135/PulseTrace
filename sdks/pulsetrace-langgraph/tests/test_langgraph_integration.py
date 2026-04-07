"""Integration tests for LangGraph context decorators."""

import sys
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

# Mock LangGraph so tests run without it installed
langgraph_mock = MagicMock()
sys.modules.setdefault("langgraph", langgraph_mock)
sys.modules.setdefault("langgraph.graph", langgraph_mock.graph)

from pulsetrace_core.exporter import SpanExporter


def test_langgraph_state_graph_tracking() -> None:
    """Test context tracking with LangGraph-like state management."""
    from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

    mock_exporter = MagicMock(spec=SpanExporter)

    # Define a LangGraph-like agent function that uses state dictionary
    @enable_shared_state_tracking(exporter=mock_exporter)
    def langgraph_node(context: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        # Simulate state updates like LangGraph nodes do
        state["counter"] = state.get("counter", 0) + 1
        state["last_updated"] = datetime.now(UTC).isoformat()

        # Return updates
        return {"increment": True}

    # Create LangGraph-like state and context
    mock_context: dict[str, Any] = {"agent_id": "test_agent"}
    mock_state: dict[str, Any] = {"counter": 0}

    # Execute the node
    result = langgraph_node(mock_context, mock_state)

    # Verify state was updated correctly
    assert result == {"increment": True}
    assert mock_state["counter"] == 1
    assert "last_updated" in mock_state

    print("✓ LangGraph state tracking works correctly")


def test_decorator_with_state_graph_pattern() -> None:
    """Test decorator with multi-node StateGraph pattern."""
    from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

    mock_exporter = MagicMock(spec=SpanExporter)

    # Simulate multiple LangGraph nodes
    @enable_shared_state_tracking(exporter=mock_exporter)
    def node1(context: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        state["node1_data"] = "processed"
        return {"node1": True}

    @enable_shared_state_tracking(exporter=mock_exporter)
    def node2(context: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        # Read data from node1
        node1_data = state.get("node1_data", "not found")
        state["node2_data"] = f"received: {node1_data}"
        return {"node2": True}

    # Execute nodes sequentially like LangGraph would
    context: dict[str, Any] = {"agent_id": "workflow_agent"}
    state: dict[str, Any] = {}

    node1(context, state)
    node2(context, state)

    # Verify data flowed between nodes
    assert state["node1_data"] == "processed"
    assert state["node2_data"] == "received: processed"

    print("✓ Multi-node StateGraph pattern works correctly")


def test_decorator_with_conditional_state_access() -> None:
    """Test decorator handles conditional state access patterns."""
    from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

    mock_exporter = MagicMock(spec=SpanExporter)

    @enable_shared_state_tracking(exporter=mock_exporter)
    def conditional_node(context: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        # Conditional state access - common in LangGraph
        if state.get("mode") == "fast":
            state["speed"] = "fast"
        elif state.get("mode") == "slow":
            state["speed"] = "slow"
        else:
            state["speed"] = "normal"

        # Handle missing keys gracefully
        state["cache_hit"] = state.get("cache_key") is not None

        return {"processed": True}

    context: dict[str, Any] = {}
    state: dict[str, Any] = {"mode": "fast"}

    result = conditional_node(context, state)

    assert result == {"processed": True}
    assert state["speed"] == "fast"
    assert state["cache_hit"] is False

    # Test with cache hit
    state["cache_key"] = "cached_value"
    conditional_node(context, state)

    assert state["cache_hit"] is True

    print("✓ Conditional state access patterns work correctly")


def test_decorator_preserves_langgraph_semantics() -> None:
    """Test that decorator doesn't break LangGraph semantics."""
    from pulsetrace_langgraph.context_decorators import enable_shared_state_tracking

    mock_exporter = MagicMock(spec=SpanExporter)

    @enable_shared_state_tracking(exporter=mock_exporter)
    def langgraph_compatible_node(
        context: dict[str, Any], state: dict[str, Any]
    ) -> dict[str, Any] | None:
        """LangGraph nodes often return None or dict for state updates."""
        # Simulate reading state
        current_value = state.get("value", 0)

        # Simulate conditional return
        if current_value >= 10:
            return None  # Signal no state updates

        # Update state
        state["value"] = current_value + 1

        # Return state updates (LangGraph pattern)
        return {"increment": True}

    context: dict[str, Any] = {"agent_id": "test_agent"}
    state: dict[str, Any] = {"value": 5}

    # Should return dict when value < 10
    result = langgraph_compatible_node(context, state)
    assert result == {"increment": True}
    assert state["value"] == 6

    # Should return None when value >= 10 (no state update)
    state["value"] = 10
    result = langgraph_compatible_node(context, state)
    assert result is None
    assert state["value"] == 10  # State unchanged when returning None

    print("✓ LangGraph semantics are preserved")


if __name__ == "__main__":
    # Run integration tests
    test_langgraph_state_graph_tracking()
    test_decorator_with_state_graph_pattern()
    test_decorator_with_conditional_state_access()
    test_decorator_preserves_langgraph_semantics()

    print("\n✅ All LangGraph integration tests passed!")
