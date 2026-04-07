# pulsetrace-mcp-server

Server-side MCP instrumentation SDK for PulseTrace. Extracts W3C `traceparent` from inbound MCP requests, creates child spans, validates tool parameters against JSON Schema manifests, and traces A2A cross-framework delegation via `x-trace-context`.

## Architecture

```text
Inbound MCP request
    │
    ├─► x-trace-context (A2A) ──► A2AContext ──► TraceContext (child span_id)
    ├─► traceparent (W3C) ───────► TraceContext.from_traceparent()
    └─► (neither) ─────────────► new TraceContext (root trace)
    │
    ▼
MCPServerTracer.handle_request → Span (framework=mcp, operation_type=tool_call)
    ▼
SpanExporter (e.g. OTLP HTTP)
```

## Quick start

```python
from pulsetrace_mcp_server import MCPServerTracer
from pulsetrace_core.exporter import OTLPHTTPExporter

tracer = MCPServerTracer(
    exporter=OTLPHTTPExporter(),
    server_name="my-mcp-server",
)

with tracer.handle_request(
    headers=dict(request.headers),
    tool_name=tool_name,
    params=params,
    manifest=SCHEMAS.get(tool_name),
) as span:
    ...
```

## MCP registry

Formal listing metadata: [`mcp-registry-spec.json`](mcp-registry-spec.json).  
Submission steps: [`REGISTRY.md`](REGISTRY.md).

## Compliance tests

See `tests/test_traceparent_propagation.py` for W3C / A2A header behavior.
