# LangGraph Quickstart — PulseTrace

This guide shows how to instrument a LangGraph `StateGraph` with PulseTrace in under 5 minutes.

## Prerequisites

- PulseTrace running locally (`docker compose --profile full -f infra/docker-compose.yml up`)
- Python 3.11+
- LangGraph installed (`pip install langgraph`)

## Install

```bash
pip install pulsetrace-langgraph
```

This also installs `pulsetrace-core` as a dependency.

## Minimal Example

```python
from pulsetrace_langgraph import LangGraphTracer
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode
from langgraph.graph import StateGraph
from typing import TypedDict

# 1. Create exporter pointing at the PulseTrace collector
exporter = OTLPHTTPExporter(endpoint="http://localhost:4318")

# 2. Create tracer (one per session, or share across the graph)
tracer = LangGraphTracer(exporter=exporter)


# 3. Define your state
class AgentState(TypedDict):
    messages: list[str]
    result: str


# 4. Wrap your nodes with tracer calls
def researcher(state: AgentState) -> AgentState:
    ctx = TraceContext()
    agent = AgentNode(
        agent_id="researcher-01",
        agent_name="Researcher",
        agent_role="research",
        framework="langgraph",
    )
    tracer.on_agent_start(ctx, agent)

    # --- your node logic here ---
    result = "research result"
    # ----------------------------

    tracer.on_agent_end(ctx, agent)
    return {**state, "result": result}


def writer(state: AgentState) -> AgentState:
    ctx = TraceContext()
    agent = AgentNode(
        agent_id="writer-01",
        agent_name="Writer",
        agent_role="writing",
        framework="langgraph",
    )
    tracer.on_agent_start(ctx, agent)

    # --- your node logic here ---
    output = f"Written: {state['result']}"
    # ----------------------------

    tracer.on_agent_end(ctx, agent)
    return {**state, "messages": state["messages"] + [output]}


# 5. Build graph as normal
graph = StateGraph(AgentState)
graph.add_node("researcher", researcher)
graph.add_node("writer", writer)
graph.add_edge("researcher", "writer")
graph.set_entry_point("researcher")
graph.set_finish_point("writer")

app = graph.compile()

# 6. Run — spans are emitted automatically
result = app.invoke({"messages": [], "result": ""})
```

## Capturing Handoffs Between Nodes

To trace inter-node message passing, call `on_message()` at handoff points:

```python
def researcher(state: AgentState) -> AgentState:
    ctx = TraceContext()
    agent = AgentNode(agent_id="researcher-01", agent_name="Researcher", agent_role="research", framework="langgraph")
    tracer.on_agent_start(ctx, agent)

    # ... research logic ...

    # Emit handoff span to writer
    tracer.on_message(ctx, {
        "event": "handoff",
        "source_agent_id": "researcher-01",
        "target_agent_id": "writer-01",
    })

    tracer.on_agent_end(ctx, agent)
    return state
```

## Tracing Tool Calls

```python
from pulsetrace_core.models import Span
from datetime import UTC, datetime
import uuid

def node_with_tool(state: AgentState) -> AgentState:
    ctx = TraceContext()
    agent = AgentNode(agent_id="tool-user-01", agent_name="ToolUser", agent_role="executor", framework="langgraph")
    tracer.on_agent_start(ctx, agent)

    # Build a tool span manually and pass it to on_tool_call
    tool_span = Span(
        span_id=uuid.uuid4(),
        trace_id=ctx.trace_id,
        parent_span_id=ctx.span_id,
        session_id=ctx.session_id,
        agent_id="tool-user-01",
        agent_name="ToolUser",
        framework="langgraph",
        operation_type="tool_call",
        start_time=datetime.now(tz=UTC),
        end_time=datetime.now(tz=UTC),
        otel_attributes={"pt.tool.name": "web_search"},
    )
    tool_span.duration_ms = 42.0
    tracer.on_tool_call(ctx, tool_span)

    tracer.on_agent_end(ctx, agent)
    return state
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_CAPTURE_PAYLOADS` | `false` | Set `true` to store input/output payloads in spans |
| `PULSETRACE_REDACT_PAYLOADS` | `false` | Redact payload content (stores size only) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://localhost:4318` | Collector endpoint (used if no `endpoint` arg passed) |

## Viewing Traces

Open http://localhost:3000 to see your traces in the PulseTrace dashboard.
The REST API is available at http://localhost:8000/api/docs.

## Next Steps

- [API Reference](../api-reference.md)
- [Deployment Guide](../deployment.md)
- [AutoGen Quickstart](autogen.md)
