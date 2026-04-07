# OTel GenAI SIG Attribute Mapping Spike

> Task: 0.4 · Time-box: 1 day · Author: Claude Code agent  
> Date: 2026-03-31  
> Status: Complete

---

## Executive Summary

The OTel GenAI SIG semantic conventions cover LLM call mechanics well (model, token counts,
prompt/completion content, system prompt) but have no concept of multi-agent topology — no
attributes for agent identity, roles, handoffs, session grouping, loop counts, or state hashes.
Approximately 40% of the PulseTrace Span model maps cleanly to standard OTel GenAI SIG or OTLP
native fields; the remaining 60% requires a custom `pt.*` namespace. This document is the
canonical mapping that drives the adapter layer in both the SDK and collector.

---

## OTel GenAI SIG Version Referenced

- **Specification URL:** https://opentelemetry.io/docs/specs/semconv/gen-ai/
- **LLM Spans URL:** https://opentelemetry.io/docs/specs/semconv/gen-ai/llm-spans/
- **Version referenced:** Semantic Conventions v1.27+ (stable for core LLM span attributes;
  agent/multi-agent attributes remain experimental as of March 2026)
- **Key documents reviewed:**
  - `gen-ai` top-level conventions (system, request, response namespaces)
  - LLM Spans spec (span kind, required/recommended attributes, events)
  - GenAI events spec (prompt event, completion event)

> **Note:** The GenAI SIG is actively developing agent-specific conventions. As of March 2026,
> no stable `gen_ai.agent.*` namespace exists in the published spec. Monitor
> https://github.com/open-telemetry/semantic-conventions for upstream progress before committing
> to any `gen_ai.agent.*` names that may conflict with future OTel-native definitions.

---

## Full Mapping Table

Categories:
- **OTLP-native** — Part of the OTLP span structure itself (not an attribute key)
- **Standard** — Defined by the OTel GenAI SIG spec; use as-is
- **Derived** — Computed from OTel fields or span metadata; no direct attribute, but inferrable
- **Custom (pt.*)** — No OTel equivalent; PulseTrace introduces a `pt.*` attribute

| PulseTrace Field | OTel GenAI SIG Attribute | Category | Required? | Notes |
|---|---|---|---|---|
| `span_id` | `span_id` (OTLP SpanContext) | OTLP-native | Always | 8-byte unique span ID in OTLP SpanContext. Not an attribute key. |
| `trace_id` | `trace_id` (OTLP SpanContext) | OTLP-native | Always | 16-byte trace ID in OTLP SpanContext. Not an attribute key. |
| `parent_span_id` | `parent_span_id` (OTLP SpanContext) | OTLP-native | When present | Root spans have no parent. OTLP ParentSpanId field. |
| `traceparent` | W3C TraceContext header | OTLP-native | Always | Carried as HTTP header `traceparent`; extracted into OTLP SpanContext by collector. Not stored as attribute. |
| `model` | `gen_ai.request.model` | Standard | Recommended | The model name as requested. May differ from `gen_ai.response.model` if the provider substitutes. |
| `input_tokens` | `gen_ai.usage.input_tokens` | Standard | Recommended | Integer count of prompt/input tokens consumed. |
| `output_tokens` | `gen_ai.usage.output_tokens` | Standard | Recommended | Integer count of completion/output tokens generated. |
| `input_text` | `gen_ai.prompt` (deprecated) / prompt event | Standard | Opt-in | OTel GenAI SIG moved away from `gen_ai.prompt` attribute toward a `gen_ai.content.prompt` span event to avoid high-cardinality attribute storage. Use the event approach. Capture is gated by `PULSETRACE_CAPTURE_PAYLOADS=true`. |
| `output_text` | `gen_ai.completion` (deprecated) / completion event | Standard | Opt-in | Same rationale as `input_text`. OTel recommends a `gen_ai.content.completion` span event. Capture is gated by `PULSETRACE_CAPTURE_PAYLOADS=true`. |
| `status` | `otel.status_code` + `otel.status_description` | OTLP-native | Always | OTLP SpanStatus: `STATUS_CODE_OK`, `STATUS_CODE_ERROR`, `STATUS_CODE_UNSET`. PulseTrace `timeout` and `cancelled` are mapped to `STATUS_CODE_ERROR` with the value stored in `pt.span.status` for fidelity. |
| `error_message` | `exception.message` (OTel exceptions convention) | Standard | When error | Paired with `exception.type` and `exception.stacktrace` per OTel exception event spec. Also store raw value in `pt.span.error_message` for easy querying. |
| `latency_ms` | Derived from `start_time_unix_nano` / `end_time_unix_nano` | Derived | Always | OTLP span timestamps are nanosecond epoch integers. `latency_ms = (end_time_unix_nano - start_time_unix_nano) / 1_000_000`. Do not store as a separate attribute — compute on read. |
| `tool_calls` | `gen_ai.tool.name` + child spans | Standard + Custom | When present | OTel GenAI SIG defines `gen_ai.tool.name` and `gen_ai.tool.call.id` for individual tool invocations. Each tool call should be a child span with `gen_ai.tool.name` set. The list structure is stored as `pt.tool_calls` (JSON-encoded) on the parent span for atomic access. |
| `session_id` | `pt.session.id` | Custom (pt.*) | Required | No OTel GenAI SIG equivalent. Groups all spans belonging to one user/workflow session. Critical for session-level degradation detection. |
| `agent_id` | `pt.agent.id` | Custom (pt.*) | Required | No OTel equivalent for multi-agent topology. Stable unique identifier for a specific agent instance within a session. |
| `agent_role` | `pt.agent.role` | Custom (pt.*) | Required | No OTel equivalent. Values: `planner`, `executor`, `critic`, `router`, `retriever`, `synthesizer`, `custom`. Drives graph topology analysis. |
| `framework` | `pt.agent.framework` | Custom (pt.*) | Required | No OTel equivalent. Values: `langgraph`, `autogen`, `crewai`, `openai-agents`, `custom`. Required for framework-specific adapter routing. |
| `cost_usd` | `pt.cost.usd` | Custom (pt.*) | Recommended | No OTel equivalent. Per-span USD cost. Computed from token counts × per-token price in SDK (price table is configurable). Stored for per-agent cost attribution rollup. |
| `handoff_to` | `pt.agent.handoff_to` | Custom (pt.*) | When present | No OTel equivalent. Agent ID of the next agent this span handed off to. Used to construct directed edges in the agent graph. |
| `loop_count` | `pt.loop.count` | Custom (pt.*) | Recommended | No OTel equivalent. Number of times this agent (`agent_id`) has been invoked in the current session (`session_id`). Used for loop detection threshold alerting (e.g., alert if > 5). |
| `state_hash` | `pt.state.hash` | Custom (pt.*) | Recommended | No OTel equivalent. SHA-256 of the serialized agent state at span end. Used for semantic stall detection: same hash across two consecutive spans from the same agent indicates a stall. |
| `framework_metadata` | `pt.framework.metadata` | Custom (pt.*) | Optional | No OTel equivalent. JSON-encoded dict of framework-specific extra data (e.g., LangGraph node name, CrewAI task description). Stored as a string attribute for passthrough. |
| `otel_attributes` | Passthrough — stored as-is | Passthrough | Optional | Raw OTel attribute dict forwarded from SDK. Any key not recognized by PulseTrace schema is stored verbatim in `otel_attributes` on the internal Span. This enables forward compatibility with new OTel GenAI SIG attributes without schema migrations. |

### Span Name Convention

OTel GenAI SIG specifies the span name should be `"{gen_ai.system} {operation}"`, e.g.
`"openai chat"`. PulseTrace sets the OTLP span name as:

```
"{framework} {span_type}"
```

Examples: `"langgraph llm_call"`, `"autogen handoff"`, `"crewai tool_call"`.

### Resource Attributes

OTLP `Resource` attributes (service-level, not span-level) that PulseTrace sets:

| Resource Attribute | Value | Notes |
|---|---|---|
| `service.name` | `"pulsetrace-{framework}"` | E.g., `"pulsetrace-langgraph"` |
| `service.version` | SDK package version | E.g., `"0.1.0"` |
| `telemetry.sdk.name` | `"pulsetrace"` | |
| `telemetry.sdk.language` | `"python"` | |
| `gen_ai.system` | Framework-mapped value | `"openai"`, `"anthropic"`, `"langchain"`, etc. — the underlying LLM provider system name per OTel spec. |

---

## Custom `pt.*` Attribute Registry

All custom attributes introduced by PulseTrace. These are the canonical names — any alias or
deprecated name must be listed here.

| Attribute Name | Type | Required | Description | Example Value |
|---|---|---|---|---|
| `pt.session.id` | `string` | Required | Stable UUID grouping all spans in one user/workflow session. | `"sess_01HX4K..."` |
| `pt.agent.id` | `string` | Required | Stable unique identifier for an agent instance within a session. Framework-specific derivation (e.g., LangGraph node name, AutoGen agent name). | `"agent_planner_01"` |
| `pt.agent.role` | `string` | Required | Functional role of the agent. Enum: `planner`, `executor`, `critic`, `router`, `retriever`, `synthesizer`, `custom`. | `"planner"` |
| `pt.agent.framework` | `string` | Required | Multi-agent framework that produced this span. Enum: `langgraph`, `autogen`, `crewai`, `openai-agents`, `custom`. | `"langgraph"` |
| `pt.agent.handoff_to` | `string` | When present | `pt.agent.id` of the agent this span is handing off control to. Absent if no handoff occurs in this span. | `"agent_executor_02"` |
| `pt.cost.usd` | `double` | Recommended | Cost in US dollars for this span, computed from token counts × per-model price. | `0.000324` |
| `pt.loop.count` | `int` | Recommended | Number of times this agent (`pt.agent.id`) has been invoked in the current session (`pt.session.id`). Starts at 1. | `3` |
| `pt.state.hash` | `string` | Recommended | SHA-256 hex digest of the serialized agent state at span completion. Used for stall detection. | `"a3f5c2..."` (64 hex chars) |
| `pt.span.status` | `string` | Required | PulseTrace canonical status. Enum: `success`, `error`, `timeout`, `cancelled`. More granular than OTLP's three-value `StatusCode`. | `"timeout"` |
| `pt.span.error_message` | `string` | When error | Raw error message string. Mirrors `exception.message` but stored as a top-level attribute for SQL query ergonomics. | `"Context window exceeded"` |
| `pt.tool_calls` | `string` | When present | JSON-encoded array of tool call objects: `[{"tool_name": str, "call_id": str, "input": any, "output": any}]`. Payload capture gated by `PULSETRACE_CAPTURE_PAYLOADS=true`. | `'[{"tool_name":"search","call_id":"tc_01","input":"...","output":"..."}]'` |
| `pt.framework.metadata` | `string` | Optional | JSON-encoded dict of framework-specific metadata not covered by other attributes. | `'{"node_name": "plan_step", "graph_id": "g_42"}'` |

### Naming Convention Rules for `pt.*`

1. Use dot-separated namespaces: `pt.{domain}.{field}`
2. Domains defined: `session`, `agent`, `cost`, `loop`, `state`, `span`, `tool`, `framework`
3. All enum values are lowercase snake_case
4. New attributes must be added to this registry before use — no ad-hoc `pt.*` keys in SDK code
5. Reserved for future use: `pt.eval.*` (evaluation results), `pt.circuit.*` (circuit breaker state), `pt.mcp.*` (MCP protocol attributes, Phase 2), `pt.a2a.*` (A2A protocol, Phase 2), `pt.shared_state.*` (Phase 3)

---

## Adapter Layer Design

The adapter runs in two directions: **ingress** (OTLP → PulseTrace internal Span) and **egress**
(PulseTrace Span → OTLP). The ingress path lives in the Go Span Collector; the egress path lives
in the Python SDK `SpanEmitter`.

### Ingress: OTLP → PulseTrace Internal Span

The Go Span Collector receives a raw OTLP `ExportTraceServiceRequest` protobuf and extracts a
`PulseTrace.Span` struct.

```
OTLP ExportTraceServiceRequest
    └── ResourceSpans[]
            └── ScopeSpans[]
                    └── Span {
                            TraceId, SpanId, ParentSpanId,
                            Name, Kind,
                            StartTimeUnixNano, EndTimeUnixNano,
                            Status { Code, Message },
                            Attributes [ KeyValue... ],
                            Events [ Event... ]
                        }
```

**Extraction rules (in priority order):**

| PulseTrace Field | Extraction Rule |
|---|---|
| `trace_id` | `Span.TraceId` (hex-encode 16 bytes) |
| `span_id` | `Span.SpanId` (hex-encode 8 bytes) |
| `parent_span_id` | `Span.ParentSpanId` (hex-encode; nil if root span) |
| `model` | `attributes["gen_ai.request.model"]` |
| `input_tokens` | `attributes["gen_ai.usage.input_tokens"]` (int) |
| `output_tokens` | `attributes["gen_ai.usage.output_tokens"]` (int) |
| `input_text` | Event `gen_ai.content.prompt` → body field; fallback: `attributes["gen_ai.prompt"]` |
| `output_text` | Event `gen_ai.content.completion` → body field; fallback: `attributes["gen_ai.completion"]` |
| `status` | `attributes["pt.span.status"]`; if absent, map OTLP StatusCode: OK→`success`, ERROR→`error`, UNSET→`success` |
| `error_message` | `attributes["pt.span.error_message"]`; fallback: exception event `exception.message` |
| `latency_ms` | `(Span.EndTimeUnixNano - Span.StartTimeUnixNano) / 1_000_000` (float64, round to 2dp) |
| `session_id` | `attributes["pt.session.id"]` (required; drop span with structured error log if absent) |
| `agent_id` | `attributes["pt.agent.id"]` (required; drop span if absent) |
| `agent_role` | `attributes["pt.agent.role"]` (required; default to `"custom"` if absent rather than dropping) |
| `framework` | `attributes["pt.agent.framework"]` (required; default to `"custom"` if absent) |
| `cost_usd` | `attributes["pt.cost.usd"]` (double; 0.0 if absent) |
| `handoff_to` | `attributes["pt.agent.handoff_to"]` (string; nil if absent) |
| `loop_count` | `attributes["pt.loop.count"]` (int; 0 if absent) |
| `state_hash` | `attributes["pt.state.hash"]` (string; empty if absent) |
| `tool_calls` | `attributes["pt.tool_calls"]` (JSON-decode string; empty list if absent) |
| `framework_metadata` | `attributes["pt.framework.metadata"]` (JSON-decode string; empty dict if absent) |
| `otel_attributes` | All remaining `Span.Attributes` key-value pairs not consumed above, stored verbatim as `map[string]any` |

**Validation and error handling:**
- Spans missing `pt.session.id` or `pt.agent.id` are dropped and a counter
  `pt_collector_span_drop_total{reason="missing_required_pt_attr"}` is incremented.
- Malformed JSON in `pt.tool_calls` or `pt.framework.metadata` causes those fields to be stored
  as empty with a warning log; the span is NOT dropped.
- Unknown `gen_ai.*` attributes are passed through to `otel_attributes` unchanged.

### Egress: PulseTrace Span → OTLP

The Python SDK `SpanEmitter` wraps the OTel Python SDK `Tracer` and constructs OTLP spans from
PulseTrace `Span` objects.

```python
# Pseudocode — not final implementation
with tracer.start_as_current_span(
    name=f"{span.framework} {span_type}",
    kind=SpanKind.CLIENT,
) as otlp_span:
    # Standard OTel GenAI SIG attributes
    otlp_span.set_attribute("gen_ai.request.model", span.model)
    otlp_span.set_attribute("gen_ai.usage.input_tokens", span.input_tokens)
    otlp_span.set_attribute("gen_ai.usage.output_tokens", span.output_tokens)

    # Custom pt.* attributes
    otlp_span.set_attribute("pt.session.id", span.session_id)
    otlp_span.set_attribute("pt.agent.id", span.agent_id)
    otlp_span.set_attribute("pt.agent.role", span.agent_role)
    otlp_span.set_attribute("pt.agent.framework", span.framework)
    otlp_span.set_attribute("pt.span.status", span.status)
    otlp_span.set_attribute("pt.cost.usd", span.cost_usd)
    otlp_span.set_attribute("pt.loop.count", span.loop_count)
    otlp_span.set_attribute("pt.state.hash", span.state_hash)

    if span.handoff_to:
        otlp_span.set_attribute("pt.agent.handoff_to", span.handoff_to)

    if span.tool_calls:
        otlp_span.set_attribute("pt.tool_calls", json.dumps(span.tool_calls))

    if span.framework_metadata:
        otlp_span.set_attribute("pt.framework.metadata", json.dumps(span.framework_metadata))

    # Payload capture (opt-in)
    if capture_payloads:
        otlp_span.add_event("gen_ai.content.prompt",
                            attributes={"gen_ai.prompt": span.input_text})
        otlp_span.add_event("gen_ai.content.completion",
                            attributes={"gen_ai.completion": span.output_text})

    # Pass through any raw otel_attributes
    for key, value in span.otel_attributes.items():
        otlp_span.set_attribute(key, value)

    # Status
    if span.status in ("error", "timeout", "cancelled"):
        otlp_span.set_status(StatusCode.ERROR, span.error_message or "")
        if span.error_message:
            otlp_span.set_attribute("pt.span.error_message", span.error_message)
    else:
        otlp_span.set_status(StatusCode.OK)
```

**Span Kind mapping:**

| PulseTrace span type | OTel SpanKind |
|---|---|
| `llm_call` | `CLIENT` (calling an external LLM API) |
| `tool_call` | `CLIENT` (calling an external tool/function) |
| `handoff` | `PRODUCER` (passing control to another agent) |
| `state_update` | `INTERNAL` |
| `message_send` | `PRODUCER` |
| `message_receive` | `CONSUMER` |
| `decision` | `INTERNAL` |
| `custom` | `INTERNAL` |

### `otel_attributes` Passthrough Dict

`otel_attributes` on the PulseTrace internal `Span` serves as a forward-compatibility buffer:

- On ingress, any `Span.Attributes` key not consumed by the extraction rules above is stored in
  `otel_attributes`. This means PulseTrace can receive spans with newer OTel GenAI SIG attributes
  (e.g., a future `gen_ai.agent.*` namespace) without requiring a schema migration.
- On egress, all entries in `otel_attributes` are emitted as OTLP span attributes verbatim.
- The `otel_attributes` dict is stored as JSONB in TimescaleDB for flexible querying.
- Keys starting with `pt.*` must NOT appear in `otel_attributes` — they must be promoted to
  first-class Span fields. The ingress adapter enforces this invariant.

---

## Recommendations for SDK Implementation

### R-1: Use `gen_ai.content.prompt` / `gen_ai.content.completion` events, not attributes

The OTel GenAI SIG deprecated storing prompts/completions as span attributes
(`gen_ai.prompt`, `gen_ai.completion`) in favor of span events. This reduces attribute
cardinality and makes payload capture opt-in at the OTLP exporter level. PulseTrace must follow
this pattern from day one. Gate on `PULSETRACE_CAPTURE_PAYLOADS=true`.

### R-2: Always set `pt.session.id` and `pt.agent.id` in the SDK — do not rely on collector inference

The collector drops spans missing these fields. The SDK must ensure they are always set before
the span is exported. Both values must be propagated through OTel Context (use `context.attach`)
so that child spans (tool calls, sub-agent calls) inherit them automatically without explicit
threading.

### R-3: Propagate `pt.session.id` via OTel Baggage for cross-process sessions

When a session crosses process boundaries (e.g., an agent calls an external microservice that
uses PulseTrace), `pt.session.id` should be propagated as W3C Baggage alongside the
`traceparent` header. The receiving SDK extracts it from Baggage and sets it on the new span.
The `pt.agent.id` is NOT propagated via Baggage — each process sets its own agent ID.

### R-4: Compute `cost_usd` in the SDK, not the collector

The collector has no knowledge of per-model pricing. The SDK should maintain a configurable
price table (default: populated with OpenAI, Anthropic, Google pricing at SDK release) and
compute `pt.cost.usd` before emitting the span. Users can override the price table via
`PULSETRACE_PRICE_TABLE_PATH` (path to a YAML file).

### R-5: Monitor OTel GenAI SIG agent conventions upstream

The OTel GenAI SIG working group is actively developing `gen_ai.agent.*` conventions. Subscribe
to https://github.com/open-telemetry/semantic-conventions/issues for agent-related issues.
When stable `gen_ai.agent.*` attributes are published, evaluate migrating `pt.agent.id`,
`pt.agent.role`, and `pt.agent.handoff_to` to the upstream names. Maintain `pt.*` aliases
during a deprecation window. This is tracked as open question **T-2** in TODO.md.

### R-6: `pt.tool_calls` JSON encoding is a stopgap

The OTel GenAI SIG defines `gen_ai.tool.name` and `gen_ai.tool.call.id` for individual tool
invocations, expecting each tool call to be a child span. PulseTrace should emit child spans for
tool calls AND store the summary in `pt.tool_calls` on the parent span for atomic access.
The child-span approach is the canonical OTel pattern; `pt.tool_calls` is a convenience
denormalization for the dashboard's span detail view.

### R-7: Do not use `gen_ai.system` for `framework`

`gen_ai.system` in the OTel GenAI SIG refers to the LLM provider system (e.g., `"openai"`,
`"anthropic"`), not the multi-agent framework. PulseTrace uses `pt.agent.framework` for the
framework name and sets `gen_ai.system` to the appropriate LLM provider string separately.
These are two orthogonal dimensions.

---

## Open Issues

| ID | Issue | Resolution Path |
|---|---|---|
| T-2 | OTel GenAI SIG may publish `gen_ai.agent.*` attributes that conflict with `pt.agent.*` | Monitor upstream; plan migration in Phase 2 if stable spec ships before v1.0 |
| T-3 | `pt.tool_calls` JSON blob is not queryable in TimescaleDB without JSONB unpacking | Phase 2: normalize tool calls into a separate `tool_call_spans` child-span table |
| T-4 | `pt.cost.usd` price table will go stale as model pricing changes | Expose `PULSETRACE_PRICE_TABLE_PATH` and ship auto-update mechanism in Phase 2 |
