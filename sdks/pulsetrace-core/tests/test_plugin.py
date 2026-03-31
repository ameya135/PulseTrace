from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode, Span
from pulsetrace_core.plugin import SpanEmitter


class ConcreteEmitter:
    """Minimal conforming SpanEmitter implementation."""

    events: list[str] = []

    def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None:
        self.events.append("start")

    def on_message(self, ctx: TraceContext, msg: dict[str, object]) -> None:
        self.events.append("message")

    def on_tool_call(self, ctx: TraceContext, span: Span) -> None:
        self.events.append("tool_call")

    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None:
        self.events.append("end")


class TestSpanEmitterProtocol:
    def test_concrete_impl_satisfies_protocol(self) -> None:
        emitter = ConcreteEmitter()
        assert isinstance(emitter, SpanEmitter)

    def test_missing_method_fails_protocol_check(self) -> None:
        class IncompleteEmitter:
            def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None:
                pass

            # missing on_message, on_tool_call, on_agent_end

        assert not isinstance(IncompleteEmitter(), SpanEmitter)
