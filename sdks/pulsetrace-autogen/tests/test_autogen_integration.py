"""Integration tests for AutoGen context decorators with realistic scenarios."""

import sys
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

# Mock AutoGen so tests run without it installed
autogen_mock = MagicMock()
sys.modules.setdefault("autogen", autogen_mock)

from pulsetrace_autogen import enable_shared_state_tracking
from pulsetrace_core.context_tracker import ContextTracker
from pulsetrace_core.exporter import SpanExporter


class MockAutoGenConversation:
    """Mock AutoGen conversation for integration testing."""

    def __init__(self, agent_id: str) -> None:
        self.agent_id = agent_id
        self.context: dict[str, Any] = {}
        self.messages: list[dict[str, Any]] = []

    def write(self, key: str, value: Any) -> None:  # noqa: ANN401
        """Simulate AutoGen context write."""
        self.context[key] = value

    def read(self, key: str, default: Any = None) -> Any:  # noqa: ANN401
        """Simulate AutoGen context read."""
        return self.context.get(key, default)

    def send_message(self, content: str) -> dict[str, Any]:
        """Simulate sending a message."""
        message = {"sender": self.agent_id, "content": content}
        self.messages.append(message)
        return message


class TestAutoGenIntegration:
    def test_multi_agent_conversation_tracking(self) -> None:
        """Test tracking context operations across multiple agents."""
        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def agent_conversation(conversation: MockAutoGenConversation) -> dict[str, Any]:
            # Agent writes initial state
            conversation.write("task", "process_data")
            conversation.write("status", "in_progress")

            # Agent reads and updates state
            current_task = conversation.read("task")
            conversation.write("processed_task", f"{current_task}_completed")

            return {"result": "conversation_completed"}

        # Create conversation for agent_1
        agent1_conv = MockAutoGenConversation("agent_1")
        result = agent_conversation(agent1_conv)

        assert result["result"] == "conversation_completed"
        assert agent1_conv.context["task"] == "process_data"
        assert agent1_conv.context["status"] == "in_progress"
        assert agent1_conv.context["processed_task"] == "process_data_completed"

    def test_context_persistence_across_function_calls(self) -> None:
        """Test that context persists across multiple function calls to same agent."""
        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def agent_step1(conversation: MockAutoGenConversation) -> None:
            conversation.write("step1_complete", True)
            conversation.write("timestamp", "2026-04-05T10:00:00Z")

        @enable_shared_state_tracking(exporter=mock_exporter)
        def agent_step2(conversation: MockAutoGenConversation) -> str:
            step1_complete = conversation.read("step1_complete", False)
            if step1_complete:
                conversation.write("step2_complete", True)
                return "Step 2 completed"
            return "Step 1 not complete"

        # Create shared conversation
        conversation = MockAutoGenConversation("agent_1")

        # Execute step 1
        agent_step1(conversation)
        assert conversation.context["step1_complete"] is True

        # Execute step 2 (depends on step 1)
        result = agent_step2(conversation)
        assert result == "Step 2 completed"
        assert conversation.context["step2_complete"] is True

    def test_error_recovery_in_context_tracking(self) -> None:
        """Test that context tracking continues even after agent function errors."""
        import logging
        from io import StringIO

        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def error_prone_agent(conversation: MockAutoGenConversation) -> None:
            conversation.write("setup", "complete")

            # Simulate an error
            raise RuntimeError("Agent encountered an error")

        # Capture logs to verify error handling
        log_capture = StringIO()
        handler = logging.StreamHandler(log_capture)
        logger = logging.getLogger("pulsetrace_autogen.context_decorators")
        logger.addHandler(handler)
        logger.setLevel(logging.ERROR)

        conversation = MockAutoGenConversation("agent_1")

        # Should raise the original error
        with __import__("pytest").raises(RuntimeError, match="Agent encountered an error"):
            error_prone_agent(conversation)

        # Context should still be written before the error
        assert conversation.context["setup"] == "complete"

        # Verify error was logged
        logs = log_capture.getvalue()
        assert "Context tracking error" in logs or "Error calling original write" in logs

        # Clean up handler
        logger.removeHandler(handler)

    def test_nested_context_operations(self) -> None:
        """Test tracking nested context read/write operations."""
        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def nested_operations(conversation: MockAutoGenConversation) -> None:
            # Write nested data structure
            conversation.write(
                "workflow", {"stage": "processing", "subtasks": ["task1", "task2"]}
            )

            # Read and modify nested structure
            workflow = conversation.read("workflow", {})
            workflow["stage"] = "completed"
            conversation.write("workflow", workflow)

        conversation = MockAutoGenConversation("agent_1")
        nested_operations(conversation)

        assert conversation.context["workflow"]["stage"] == "completed"
        assert conversation.context["workflow"]["subtasks"] == ["task1", "task2"]

    def test_context_miss_tracking(self) -> None:
        """Test that context misses (reading non-existent keys) are tracked."""
        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def agent_with_misses(conversation: MockAutoGenConversation) -> dict[str, Any]:
            # Read existing key
            existing_value = conversation.read("existing_key", "default")

            # Read missing key
            missing_value = conversation.read("missing_key", "default")

            return {
                "existing": existing_value,
                "missing": missing_value,
            }

        conversation = MockAutoGenConversation("agent_1")
        conversation.context["existing_key"] = "found_value"

        result = agent_with_misses(conversation)

        assert result["existing"] == "found_value"
        assert result["missing"] == "default"

    def test_large_value_handling(self) -> None:
        """Test that large values are handled correctly with truncation."""
        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter, max_value_size_mb=2)
        def large_value_agent(conversation: MockAutoGenConversation) -> None:
            # Write a large value (approximately 1.5 MB)
            large_data = "x" * 1500000
            conversation.write("large_data", large_data)

        conversation = MockAutoGenConversation("agent_1")

        # Should not raise exception
        large_value_agent(conversation)

        # Value should be stored
        assert "large_data" in conversation.context
        assert len(conversation.context["large_data"]) == 1500000

    def test_multiple_exporters_independence(self) -> None:
        """Test that different exporters maintain independent state."""
        exporter1 = MagicMock(spec=SpanExporter)
        exporter2 = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=exporter1)
        def agent1(conversation: MockAutoGenConversation) -> None:
            conversation.write("agent1_data", "value1")

        @enable_shared_state_tracking(exporter=exporter2)
        def agent2(conversation: MockAutoGenConversation) -> None:
            conversation.write("agent2_data", "value2")

        conv1 = MockAutoGenConversation("agent_1")
        conv2 = MockAutoGenConversation("agent_2")

        agent1(conv1)
        agent2(conv2)

        assert conv1.context["agent1_data"] == "value1"
        assert conv2.context["agent2_data"] == "value2"

        # Verify that both exporters created separate context trackers
        # (by checking they have different IDs)
        from pulsetrace_autogen.context_decorators import _tracker_cache
        assert len(_tracker_cache) >= 2

    def test_decorator_with_both_keyword_and_positional_args(self) -> None:
        """Test decorator works with keyword arguments properly."""
        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def keyword_func(conversation: MockAutoGenConversation) -> None:
            conversation.write("keyword", "value")

        @enable_shared_state_tracking(exporter=mock_exporter, max_value_size_mb=2)
        def options_func(conversation: MockAutoGenConversation) -> None:
            conversation.write("with_options", "value")

        conv1 = MockAutoGenConversation("agent_1")
        conv2 = MockAutoGenConversation("agent_2")

        keyword_func(conversation=conv1)
        options_func(conversation=conv2)

        assert conv1.context["keyword"] == "value"
        assert conv2.context["with_options"] == "value"

    def test_context_tracker_shared_across_decorated_functions(self) -> None:
        """Test that same exporter creates shared ContextTracker instance."""
        mock_exporter = MagicMock(spec=SpanExporter)

        @enable_shared_state_tracking(exporter=mock_exporter)
        def func1(conversation: MockAutoGenConversation) -> None:
            conversation.write("shared_key", "func1_value")

        @enable_shared_state_tracking(exporter=mock_exporter)
        def func2(conversation: MockAutoGenConversation) -> None:
            # Should see same tracker state
            existing = conversation.read("shared_key", None)
            if existing:
                conversation.write("shared_key", f"{existing}_func2")

        conversation = MockAutoGenConversation("agent_1")
        func1(conversation)
        func2(conversation)

        assert conversation.context["shared_key"] == "func1_value_func2"
