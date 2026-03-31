from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from .context import TraceContext
    from .models import AgentNode, Span


@runtime_checkable
class SpanEmitter(Protocol):
    """
    Semver-stable plugin protocol. Implement this to integrate any framework
    with PulseTrace observability.

    STABILITY GUARANTEE:
    - Breaking changes (method removal/signature change) require a MAJOR version bump
      with a published migration guide.
    - Additive changes (new methods with default implementations) are MINOR version only.
    - Do not change this interface without updating Docs/plugin-interface.md.
    """

    def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None: ...
    def on_message(self, ctx: TraceContext, msg: dict[str, object]) -> None: ...
    def on_tool_call(self, ctx: TraceContext, span: Span) -> None: ...
    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None: ...
