# Anthropic MCP registry — submission checklist

This package (`pulsetrace-mcp-server`) is a **Python library** for instrumenting MCP servers, not a standalone MCP server executable. Registry listings typically describe **hosted** MCP servers; for PulseTrace we submit:

1. **Specification:** [`mcp-registry-spec.json`](mcp-registry-spec.json) — metadata, capabilities, transport notes.
2. **Documentation:** upstream [`README.md`](README.md) — integration steps and trace propagation behavior.
3. **Verification:** run tests, including [`tests/test_traceparent_propagation.py`](tests/test_traceparent_propagation.py).

## Pre-submission verification

- [ ] W3C `traceparent` format validated (`00-<trace_id>-<parent_id>-<flags>`).
- [ ] Child spans inherit parent `trace_id`; new `span_id` generated per request.
- [ ] `x-trace-context` (A2A) parsed when present; falls back to `traceparent`.
- [ ] Headers matched case-insensitively.
- [ ] JSON Schema validation attributes (`pt.mcp.schema_valid`, `pt.mcp.schema_errors`) recorded on spans.

## Submission steps (Anthropic MCP registry)

1. Ensure repository is public and version tagged (e.g. `v0.1.0`).
2. Attach `mcp-registry-spec.json` and repository URL per registry instructions.
3. Describe security model: no trace payload leaves customer systems except via customer-configured OTLP export.

## Support

File issues at the PulseTrace GitHub repository.
