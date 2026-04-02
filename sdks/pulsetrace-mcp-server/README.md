# pulsetrace-mcp-server

Server-side MCP instrumentation SDK for PulseTrace. Extracts W3C `traceparent` from inbound MCP requests, creates child spans, validates tool parameters against JSON Schema manifests, and traces A2A cross-framework delegation via `x-trace-context`.
