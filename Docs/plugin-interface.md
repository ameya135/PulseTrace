# PulseTrace Plugin Interface — SpanEmitter Protocol

**Version:** 1.0  
**Status:** Stable  
**Last updated:** 2026-03-31

---

## Overview

`SpanEmitter` is the semver-stable plugin protocol that enables any agent framework to emit
structured observability data into PulseTrace without depending on framework-specific internals.
All first-party PulseTrace SDKs (langgraph, autogen, crewai, openai-agents) implement this protocol.
Third-party integrations may also implement it to gain full observability support.

---

## The SpanEmitter Protocol

```python
from typing import Protocol, runtime_checkable
from pulsetrace_core import SpanEmitter, TraceContext, Span, AgentNode


@runtime_checkable
class SpanEmitter(Protocol):
    def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None: ...
    def on_message(self, ctx: TraceContext, msg: dict) -> None: ...
    def on_tool_call(self, ctx: TraceContext, span: Span) -> None: ...
    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None: ...
```

### Methods

| Method | When called | Key arguments |
|--------|-------------|---------------|
| `on_agent_start` | Immediately before an agent begins executing | `ctx`: active trace context; `agent`: AgentNode with id, name, framework |
| `on_message` | When an agent sends or receives a message | `ctx`: active trace context; `msg`: raw message dict (framework-specific shape) |
| `on_tool_call` | When an agent invokes a tool or sub-agent | `ctx`: active trace context; `span`: Span with tool call details already populated |
| `on_agent_end` | Immediately after an agent finishes (success or error) | `ctx`: active trace context; `agent`: same AgentNode as `on_agent_start` |

### TraceContext

`TraceContext` carries W3C-compatible trace propagation state:

```python
@dataclass
class TraceContext:
    trace_id: uuid.UUID       # shared across all spans in one workflow run
    span_id: uuid.UUID        # unique per operation
    session_id: uuid.UUID     # shared across the user session
    parent_span_id: Optional[uuid.UUID] = None

    def traceparent(self) -> str: ...         # W3C traceparent header
    def child(self) -> TraceContext: ...       # derive a child context
    @classmethod
    def from_traceparent(cls, header: str, ...) -> TraceContext: ...
```

---

## Minimal Implementation Example

```python
from pulsetrace_core import SpanEmitter, TraceContext, Span, AgentNode


class MyFrameworkEmitter:
    """SpanEmitter implementation for MyFramework."""

    def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None:
        print(f"[{ctx.trace_id}] Agent {agent.agent_name} starting")

    def on_message(self, ctx: TraceContext, msg: dict) -> None:
        print(f"[{ctx.trace_id}] Message: role={msg.get('role')}")

    def on_tool_call(self, ctx: TraceContext, span: Span) -> None:
        print(f"[{ctx.trace_id}] Tool call: {span.operation_type}")

    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None:
        print(f"[{ctx.trace_id}] Agent {agent.agent_name} finished")


# Verify it satisfies the protocol at runtime
assert isinstance(MyFrameworkEmitter(), SpanEmitter)
```

---

## Registering a Custom Emitter with the Tracer

`SpanEmitter` and `Tracer` are complementary but independent:

- **`Tracer`** is a context manager that creates and exports `Span` objects to the collector.
- **`SpanEmitter`** is a callback interface for framework-level hooks (agent lifecycle events).

A framework adapter typically holds both:

```python
from pulsetrace_core import Tracer, OTLPHTTPExporter, TraceContext, AgentNode
from my_package import MyFrameworkEmitter

exporter = OTLPHTTPExporter(endpoint="http://localhost:4318")
tracer = Tracer(exporter=exporter, capture_payloads=False)
emitter = MyFrameworkEmitter()

# In your framework callback:
ctx = TraceContext()
agent = AgentNode(agent_id="planner-1", agent_name="Planner", framework="custom")

emitter.on_agent_start(ctx, agent)

with tracer.start_span(
    agent_id=agent.agent_id,
    agent_name=agent.agent_name,
    framework=agent.framework,
    operation_type="llm_call",
    parent_ctx=ctx,
) as span:
    span.input_tokens = 512
    span.model = "gpt-4o"
    # ... run LLM call ...
    span.output_tokens = 128
    span.cost_usd = 0.004

emitter.on_agent_end(ctx, agent)
```

---

## Semver Stability Guarantee

| Change type | Version impact | Required action |
|-------------|---------------|-----------------|
| Remove or rename a method | MAJOR bump (e.g. 1.x → 2.0) | Publish migration guide (see template below) |
| Change method signature (new required parameter) | MAJOR bump | Publish migration guide |
| Add new method with a default `...` body | MINOR bump | Document in changelog |
| Internal implementation change with no interface effect | PATCH bump | Changelog entry only |

**Rule:** Do not modify this file or `plugin.py` without a corresponding version bump decision
and, for MAJOR changes, a completed migration guide.

---

## Migration Guide Template (for MAJOR version breaks)

When a breaking change is required, create a file at `Docs/migrations/vN-to-vM.md` using this
template:

```markdown
# Migration Guide: SpanEmitter vN → vM

## What changed
<describe the removed/renamed method or signature change>

## Why
<rationale for the breaking change>

## Before (vN)
```python
# old code
```

## After (vM)
```python
# new code
```

## Automated migration
<link to codemod script or sed one-liner if applicable>

## Deadline
vN support ends: <date, minimum 6 months after vM release>
```

---

## Implementing Protocol Compliance Tests

Include this in your SDK's test suite:

```python
from pulsetrace_core import SpanEmitter
from my_package import MyFrameworkEmitter


def test_emitter_satisfies_protocol() -> None:
    assert isinstance(MyFrameworkEmitter(), SpanEmitter)


def test_incomplete_emitter_fails_protocol_check() -> None:
    class Incomplete:
        def on_agent_start(self, ctx, agent): pass
        # missing three methods

    assert not isinstance(Incomplete(), SpanEmitter)
```

---

## File Ownership

This document is owned by the PulseTrace SDK team. Changes require review from at least one
maintainer familiar with the semver policy above. The canonical implementation lives at:

- `sdks/pulsetrace-core/src/pulsetrace_core/plugin.py`
- `sdks/pulsetrace-core/tests/test_plugin.py`
