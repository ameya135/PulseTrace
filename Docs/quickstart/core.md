# Core SDK Quickstart — PulseTrace

`pulsetrace-core` is the framework-agnostic SDK. Use it to instrument any custom multi-agent system or to build your own framework adapter.

## Prerequisites

- PulseTrace running locally (`docker compose --profile full -f infra/docker-compose.yml up`)
- Python 3.11+

## Install

```bash
pip install pulsetrace-core
```

## Minimal Example — Context Manager API

The `Tracer.start_span()` context manager is the simplest way to instrument any code:

```python
from pulsetrace_core.tracer import Tracer
from pulsetrace_core.exporter import OTLPHTTPExporter

# 1. Create tracer
tracer = Tracer(
    exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"),
    capture_payloads=False,  # set True to store input/output in spans
)

# 2. Instrument agent execution with context manager
with tracer.start_span(
    agent_id="my-agent-01",
    agent_name="MyAgent",
    framework="custom",
    operation_type="llm_call",
) as span:
    # Set payload before your logic runs (only stored if capture_payloads=True)
    span.input_payload = {"prompt": "What is the weather in NYC?"}

    # --- your agent logic here ---
    response = "Sunny, 22°C"
    # ----------------------------

    span.output_payload = {"response": response}
    span.model = "gpt-4o-mini"
    span.input_tokens = 15
    span.output_tokens = 8
    span.cost_usd = 0.000018
```

The span is automatically exported when the `with` block exits (even on exception — status is set to `"error"` automatically).

## Nested Spans (Parent/Child)

```python
from pulsetrace_core.tracer import Tracer
from pulsetrace_core.context import TraceContext
from pulsetrace_core.exporter import OTLPHTTPExporter

tracer = Tracer(exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"))

# Parent span — represents the overall workflow
parent_ctx = TraceContext()

with tracer.start_span(
    agent_id="orchestrator",
    agent_name="Orchestrator",
    framework="custom",
    operation_type="decision",
    parent_ctx=parent_ctx,
) as orchestrator_span:

    # Child span — a sub-task delegated to another agent
    child_ctx = parent_ctx.child()

    with tracer.start_span(
        agent_id="worker-01",
        agent_name="Worker",
        framework="custom",
        operation_type="llm_call",
        parent_ctx=child_ctx,
    ) as worker_span:
        worker_span.model = "gpt-4o-mini"
        worker_span.input_tokens = 200
        worker_span.output_tokens = 50
        # ... worker logic ...
```

## MCP Tool Span

For MCP (Model Context Protocol) tool calls, use `start_mcp_span()` which injects W3C traceparent headers automatically:

```python
outbound_headers: dict = {}

with tracer.start_mcp_span(
    agent_id="my-agent-01",
    agent_name="MyAgent",
    tool_name="filesystem__read_file",
    outbound_headers=outbound_headers,
    server_manifest={"name": "filesystem", "version": "1.0"},
) as span:
    # outbound_headers now contains "traceparent" for cross-boundary propagation
    response = call_mcp_server(headers=outbound_headers, path="/data/report.txt")
    span.output_payload = {"content": response}
```

## Manual Span Construction

For full control, construct `Span` objects directly:

```python
from pulsetrace_core.models import Span, AgentNode
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from datetime import UTC, datetime
import uuid

exporter = OTLPHTTPExporter(endpoint="http://localhost:4318")
ctx = TraceContext()

span = Span(
    span_id=uuid.uuid4(),
    trace_id=ctx.trace_id,
    parent_span_id=ctx.parent_span_id,
    session_id=ctx.session_id,
    agent_id="custom-agent-01",
    agent_name="CustomAgent",
    framework="custom",
    operation_type="tool_call",
    start_time=datetime.now(tz=UTC),
    end_time=datetime.now(tz=UTC),
    otel_attributes={
        "pt.tool.name": "database_query",
        "pt.tool.input": "SELECT * FROM users LIMIT 10",
    },
)
span.duration_ms = 12.5
span.status = "ok"

exporter.export(span)
```

## Implementing a Custom SpanEmitter Plugin

To build a first-class framework adapter (like `pulsetrace-langgraph`), implement the `SpanEmitter` protocol:

```python
from pulsetrace_core.exporter import SpanExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode, Span


class MyFrameworkTracer:
    """SpanEmitter for MyFramework."""

    def __init__(self, exporter: SpanExporter, session_id=None):
        self._exporter = exporter
        self._session_id = session_id or __import__("uuid").uuid4()
        self._active_spans: dict[str, tuple[Span, TraceContext]] = {}

    def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None:
        from datetime import UTC, datetime
        span = Span(
            span_id=ctx.span_id,
            trace_id=ctx.trace_id,
            parent_span_id=ctx.parent_span_id,
            session_id=ctx.session_id,
            agent_id=agent.agent_id,
            agent_name=agent.agent_name,
            agent_role=agent.agent_role,
            framework="my-framework",
            operation_type="llm_call",
            start_time=datetime.now(tz=UTC),
        )
        self._active_spans[agent.agent_id] = (span, ctx)

    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None:
        from datetime import UTC, datetime
        entry = self._active_spans.pop(agent.agent_id, None)
        if entry is None:
            return
        span, _ = entry
        span.end_time = datetime.now(tz=UTC)
        span.duration_ms = (span.end_time - span.start_time).total_seconds() * 1000
        self._exporter.export(span)

    def on_message(self, ctx: TraceContext, msg: dict) -> None:
        pass  # implement per-framework message span logic

    def on_tool_call(self, ctx: TraceContext, span: Span) -> None:
        self._exporter.export(span)
```

## Exporter Options

| Exporter | Description |
|----------|-------------|
| `OTLPHTTPExporter` | HTTP/JSON OTLP to Go collector. Default. Fire-and-forget (never blocks). |

Custom exporters can be implemented by subclassing `SpanExporter` and implementing `export(span: Span) -> None`.

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_CAPTURE_PAYLOADS` | `false` | Set `true` to store input/output payloads in spans |
| `PULSETRACE_REDACT_PAYLOADS` | `false` | Redact payload content (stores size only) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://localhost:4318` | Collector endpoint (used by `OTLPHTTPExporter` if no `endpoint` arg passed) |

## Viewing Traces

Open http://localhost:3000. The REST API is at http://localhost:8000/api/docs.

## Next Steps

- [API Reference](../api-reference.md)
- [Deployment Guide](../deployment.md)
- [LangGraph Quickstart](langgraph.md)
