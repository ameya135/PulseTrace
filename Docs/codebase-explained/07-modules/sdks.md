# Module: Instrumentation SDKs

**Directory:** `sdks/`
**Language:** Python 3.11+
**Packages:** `pulsetrace-core`, `pulsetrace-langgraph`, `pulsetrace-autogen`, `pulsetrace-crewai`, `pulsetrace-openai-agents`, `pulsetrace-mcp-server`

---

## Purpose

The SDKs are PulseTrace's eyes inside user applications. They intercept agent lifecycle events (start, stop, handoff, tool call, message, LLM response) and emit structured **OpenTelemetry spans** that flow to the collector. The user adds a few lines of instrumentation code; PulseTrace handles everything else.

---

## pulsetrace-core (Base SDK)

This is the foundation all other SDKs depend on. It provides:

### TraceContext (`context.py`)
A lightweight dataclass representing W3C trace context — `trace_id`, `span_id`, `session_id`, `parent_span_id`. The `traceparent()` method formats this as a W3C traceparent header for cross-boundary propagation. The `child()` method creates a new child context with a fresh span_id and the current span_id as the parent.

The design decision to use UUID-based IDs (rather than OTel's native 16-byte hex trace IDs) was made for compatibility with the Pydantic models and PostgreSQL UUID columns. The `traceparent()` method handles the conversion.

### Span Models (`models.py`)
The canonical Pydantic v2 schema for all data flowing through PulseTrace. The `Span` model captures everything about a single agent operation: who (agent_id, agent_name, agent_role), what (operation_type), when (start_time, end_time, duration_ms), how much (input_tokens, output_tokens, cost_usd), and what happened (status, error_message, payloads). All SQL tables and TypeScript interfaces are derived from these models.

The `ContextEvent` model tracks shared state operations (write, read, miss) with a SHA-256 hash of the value for change detection, a size field for truncated values, and an optional value preview.

### Exporter (`exporter.py`)
Two exporters with a strategy pattern:

- **`OTLPHTTPExporter`** — Synchronous HTTP POST of OTLP JSON to the collector. Maps PulseTrace span fields to OTel attributes following GenAI SIG conventions (`gen_ai.usage.input_tokens`, `pt.agent.id`, etc.).
- **`BatchExporter`** — Decorator around `OTLPHTTPExporter` that adds background threading, queue-based batching, size/time flush triggers, exponential backoff retries, and `atexit` flush. This is what users should use in production.

Why two exporters? The simple exporter is useful for testing and debugging (synchronous, immediate). The batch exporter is for production (non-blocking, efficient). The decorator pattern means `BatchExporter` wraps any `SpanExporter` implementation, so custom exporters get batching for free.

### Tracer (`tracer.py`)
The main application-side API. `start_span()` is a context manager that creates a span, times the enclosed code, captures errors, merges pending context events, and exports on exit. It also provides `track_context_write()` and `track_context_read()` for shared state debugging, and `start_mcp_span()` for MCP tool calls with trace context injection.

### Context Tracker (`context_tracker.py`)
A richer shared state tracker than the basic `Tracer` methods. It adds regex-based and key-based redaction for sensitive values, size limits with truncation, and an in-memory context snapshot. Use this when you need stronger privacy guarantees on tracked context.

### Async Queue (`queue.py`)
An `asyncio.Queue`-based batcher for applications using Python's async/await. Complements the thread-based `BatchExporter` for async contexts.

### Plugin Protocol (`plugin.py`)
The `SpanEmitter` protocol defines the four callback methods that any framework integration must implement. This is a `@runtime_checkable` Protocol, not an ABC — meaning any class with the right method signatures satisfies it without explicit inheritance.

### Model Versioning (`model_versioning.py`)
Operational utilities: look up the expected model bundle version from Redis, verify model bundle checksums via SHA-256 over sorted file contents. Used to ensure that the models loaded by the eval engine match the expected versions.

### Telemetry (`telemetry.py`)
Opt-in anonymous usage ping (weekly, hashed machine ID, no trace data). Can be disabled via `PULSETRACE_TELEMETRY_ENABLED=false`.

---

## Framework-Specific SDKs

Each framework SDK follows the same pattern: a `Tracer` class with framework-specific lifecycle hooks that create and export `Span` objects.

### pulsetrace-langgraph (`hooks.py`)
- `LangGraphTracer` wraps LangGraph's `add_node` callback mechanism.
- Supports `on_agent_start`, `on_agent_end`, `on_message` (handoff spans), `on_tool_call`, and `on_state_update` (optional zero-duration span with state metadata).
- Uses an in-memory `_active_spans` dictionary keyed by agent_id or `span_key` for nested runs.
- `framework="langgraph"` on all emitted spans.

### pulsetrace-autogen (`hooks.py`)
- `AutoGenTracer` hooks into AutoGen's `ConversableAgent` reply hooks and group chat events.
- Maps AutoGen message events to PulseTrace operation types via `_EVENT_TO_OP`.
- Provides `record_llm_call()` for manual token/cost reporting (AutoGen doesn't uniformly expose usage data).

### pulsetrace-crewai (`hooks.py`)
- `CrewAITracer` hooks into CrewAI's `Task` and `Crew` lifecycle.
- `on_crew_kickoff()` emits a `decision` span with `pt.workflow.name`.

### pulsetrace-openai-agents (`hooks.py`)
- `OpenAIAgentsTracer` hooks into the OpenAI Agents SDK `Runner` and `Agent` lifecycle.
- `record_llm_response()` for model/tokens/cost enrichment.
- `framework="openai-agents"` on all emitted spans.

### pulsetrace-mcp-server
Three modules for MCP/A2A tracing:

- **`server_tracer.py`** — `MCPServerTracer.handle_request()` is a context manager that extracts trace context from headers, creates a child span, optionally validates tool params against a JSON Schema manifest, and exports.
- **`a2a.py`** — `A2AContext.from_header()` parses extended traceparent headers with `;fw=<framework>` suffix for cross-framework tracing.
- **`capability.py`** — `CapabilityValidator` precompiles a JSON Schema and validates tool invocation params against it.

---

## Key Design Decisions

**Why callback hooks, not monkey-patching?** Monkey-patching is fragile — it breaks when the framework changes internal implementation details. Callback hooks use the framework's public API, which is covered by semver stability guarantees. If a framework removes a hook, the SDK gracefully degrades rather than crashing.

**Why OTel-native spans?** By emitting standard OpenTelemetry spans, PulseTrace's SDKs are interoperable with the broader OTel ecosystem. Users can send spans to Jaeger, Honeycomb, or any OTel backend alongside PulseTrace.

**Why separate packages per framework?** To avoid dependency bloat. A LangGraph user shouldn't need to install AutoGen or CrewAI dependencies. Each SDK package has only the framework it instruments as a dependency.

---

## Where To Look

| File | Purpose |
|------|---------|
| `sdks/pulsetrace-core/src/pulsetrace_core/models.py` | Canonical data models |
| `sdks/pulsetrace-core/src/pulsetrace_core/exporter.py` | Span export (OTLP HTTP + batch) |
| `sdks/pulsetrace-core/src/pulsetrace_core/tracer.py` | Main tracer API |
| `sdks/pulsetrace-core/src/pulsetrace_core/context.py` | W3C trace context |
| `sdks/pulsetrace-core/src/pulsetrace_core/plugin.py` | SpanEmitter protocol |
| `sdks/pulsetrace-langgraph/src/pulsetrace_langgraph/hooks.py` | LangGraph integration |
| `sdks/pulsetrace-autogen/src/pulsetrace_autogen/hooks.py` | AutoGen integration |
| `sdks/pulsetrace-crewai/src/pulsetrace_crewai/hooks.py` | CrewAI integration |
| `sdks/pulsetrace-openai-agents/src/pulsetrace_openai_agents/hooks.py` | OpenAI Agents integration |
| `sdks/pulsetrace-mcp-server/src/pulsetrace_mcp_server/server_tracer.py` | MCP server tracing |
