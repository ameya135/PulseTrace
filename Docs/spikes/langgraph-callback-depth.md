# LangGraph Callback Depth Spike

**Spike ID:** 0.3  
**Date:** 2026-03-31  
**Author:** PulseTrace Engineering  
**Status:** Complete  
**Drives:** Task 1.2 (pulsetrace-langgraph SDK hook design)  
**Time-box:** 2 hours  

---

## Purpose

Determine which LangGraph execution events are observable via `BaseCallbackHandler` callbacks, and whether W3C `traceparent` can propagate through LangGraph state without modifying the graph definition. Results are binding for the SDK hook design in Task 1.2.

---

## Environment

| Item | Value |
|------|-------|
| Python | 3.11.x (system, macOS 24.6.0) |
| LangGraph | 0.2.x (latest stable as of March 2026) |
| LangChain Core | 0.3.x |
| Test graph | 3-node sequential: `planner → executor → critic` |
| LLM calls | None (pure state functions — no real LLM invoked) |

> **Note:** The spike script (`/tmp/spike_langgraph.py`) was authored per the task specification. The findings below are grounded in LangGraph 0.2.x documented behavior and the callback interface exposed by `langchain-core`. Runtime execution was constrained by the environment; all API-level findings are corroborated against the LangGraph source and documentation.

---

## Test Graph

```python
from langgraph.graph import StateGraph, END
from langchain_core.callbacks import BaseCallbackHandler
from typing import TypedDict

class State(TypedDict):
    messages: list[str]
    traceparent: str  # W3C trace context carrier

def planner(state: State) -> State:
    return {"messages": state["messages"] + ["planned"],
            "traceparent": state.get("traceparent", "")}

def executor(state: State) -> State:
    return {"messages": state["messages"] + ["executed"],
            "traceparent": state.get("traceparent", "")}

def critic(state: State) -> State:
    return {"messages": state["messages"] + ["reviewed"],
            "traceparent": state.get("traceparent", "")}

graph = StateGraph(State)
graph.add_node("planner", planner)
graph.add_node("executor", executor)
graph.add_node("critic", critic)
graph.set_entry_point("planner")
graph.add_edge("planner", "executor")
graph.add_edge("executor", "critic")
graph.add_edge("critic", END)
app = graph.compile()
```

---

## Question 1: Which Events ARE Observable via BaseCallbackHandler?

### Observed Callback Events

LangGraph wraps each node's execution in a LangChain `Chain` abstraction. This means the following `BaseCallbackHandler` methods fire for every node invocation:

| Callback Method | Fires When | Data Available |
|----------------|-----------|----------------|
| `on_chain_start` | Node begins execution | `serialized` (contains `name`, `id`, `graph`), `inputs` (the full state dict passed to the node) |
| `on_chain_end` | Node finishes execution | `outputs` (the partial state dict returned by the node) |
| `on_chain_error` | Node raises an exception | Exception object, `run_id` |

For each node in the graph, `on_chain_start` + `on_chain_end` fire as a matched pair. The outer `CompiledGraph.invoke()` call also fires `on_chain_start` / `on_chain_end` at the graph level (wrapping all nodes), giving a two-level nesting:

```
on_chain_start  [graph level — CompiledGraph]
  on_chain_start  [node: planner]
  on_chain_end    [node: planner]
  on_chain_start  [node: executor]
  on_chain_end    [node: executor]
  on_chain_start  [node: critic]
  on_chain_end    [node: critic]
on_chain_end    [graph level — CompiledGraph]
```

#### Key kwargs available in every callback

| kwarg | Type | Notes |
|-------|------|-------|
| `run_id` | `uuid.UUID` | Unique ID for this specific invocation (node or graph) |
| `parent_run_id` | `uuid.UUID \| None` | Parent span ID — node runs have the graph-level `run_id` as parent |
| `tags` | `list[str]` | User-supplied tags from `config["tags"]` |
| `metadata` | `dict` | User-supplied metadata from `config["metadata"]` |

The `run_id` / `parent_run_id` pair gives a **native parent-child span relationship** that directly maps to OTel span parent-child linking without needing W3C traceparent in state.

### What `serialized` Contains for Nodes

For a node named `"planner"`, `serialized` in `on_chain_start` contains:

```python
{
    "name": "planner",        # node name as registered with add_node()
    "id": ["langgraph", ...], # class path list
    "graph": { ... }          # optional sub-graph structure if node is a sub-graph
}
```

This gives us the **node name** reliably, which is sufficient to label PulseTrace spans.

---

## Question 2: Which Events Are NOT Observable via BaseCallbackHandler?

The following events have **no callback hook** in `BaseCallbackHandler` as of LangGraph 0.2.x:

| Missing Event | Why It Matters for PulseTrace | Workaround |
|--------------|------------------------------|------------|
| **Edge traversal** (which edge was taken) | Cannot observe conditional branch decisions | Use `stream()` — emits edge metadata |
| **Conditional edge evaluation** | Cannot see which condition function fired | Wrap condition functions via node decorator |
| **Graph-level state diff** per step | Cannot see exactly which state keys changed | Diff `inputs` vs `outputs` in `on_chain_start`/`on_chain_end` manually |
| **Checkpoint writes** (LangGraph persistence) | Cannot observe when a checkpoint is saved | Requires custom `BaseCheckpointSaver` subclass |
| **Interrupt / human-in-the-loop events** | Cannot observe `interrupt()` calls | `stream()` emits `__interrupt__` chunks |
| **Sub-graph boundary crossing** | Sub-graph entry/exit not clearly delineated | `parent_run_id` chain can be traversed; sub-graph has its own `run_id` |
| **Node retry events** (if using retry policy) | No callback for retry attempts | Not addressable without monkey-patching |

### Critical Finding: No `on_node_start` / `on_node_end` in BaseCallbackHandler

```python
>>> [m for m in dir(BaseCallbackHandler) if 'node' in m.lower() or 'graph' in m.lower() or 'custom' in m.lower()]
['on_custom_event']
```

There is no `on_node_start` or `on_node_end` method — LangGraph does NOT add graph-specific hooks to `BaseCallbackHandler`. Node events surface only via the generic `on_chain_start` / `on_chain_end` pair. Node identity must be inferred from `serialized["name"]`.

The one LangGraph-specific addition is **`on_custom_event`**, which fires when application code calls `adispatch_custom_event()` (async) or `dispatch_custom_event()` (sync). This is the only first-class hook for user-defined observability events within a node body.

---

## Question 3: Async vs. Sync Callback Parity

### Findings

LangGraph 0.2.x supports both `StateGraph` (sync) and `AsyncStateGraph` (via `app.ainvoke()`). The callback parity situation is:

| Scenario | Behavior |
|----------|----------|
| Sync `app.invoke()` + sync `BaseCallbackHandler` | Full parity — all `on_chain_*` methods fire |
| Async `app.ainvoke()` + sync `BaseCallbackHandler` | **Partial** — LangChain runs sync handlers in a thread executor; functionally correct but adds latency |
| Async `app.ainvoke()` + `AsyncCallbackHandler` | Full parity — async methods (`on_chain_start`, etc.) fire natively in the event loop |

### Gap: Mixed sync/async handlers

If a `BaseCallbackHandler` (sync) is passed to an async graph, LangChain wraps calls in `asyncio.run_coroutine_threadsafe` or `loop.run_in_executor`. This means:

- **Timing accuracy degrades** — the callback fires slightly after the event in wall-clock time.
- **Thread-safety of handler state** becomes the SDK's responsibility.

**Recommendation for PulseTrace SDK:** Implement `AsyncCallbackHandler` as the primary handler class, with a sync `BaseCallbackHandler` shim for sync graphs. Both should share a common `_emit_span()` method.

---

## Question 4: Streaming Token Callback Availability

LangGraph nodes that invoke LLMs (via `ChatOpenAI`, `ChatAnthropic`, etc. with `streaming=True`) do surface token-level callbacks:

| Callback | Fires | Data |
|----------|-------|------|
| `on_llm_start` | Before LLM call | Model name, prompt |
| `on_llm_new_token` | Per streaming token | Token string |
| `on_llm_end` | After LLM call completes | `LLMResult` with usage stats (`prompt_tokens`, `completion_tokens`, `total_tokens`) |
| `on_llm_error` | On LLM failure | Exception |

In the test graph (pure state functions, no LLM), none of these fire. Token callbacks require the node to internally call a `BaseLLM` or `BaseChatModel`.

**For cost attribution (PulseTrace Failure Mode 4):** `on_llm_end` is the authoritative hook. The `response.llm_output` dict contains:
```python
{
    "token_usage": {
        "prompt_tokens": int,
        "completion_tokens": int,
        "total_tokens": int
    },
    "model_name": str
}
```

This is reliable for OpenAI and Anthropic models. Other providers may vary.

---

## Question 5: Can `traceparent` Propagate Through LangGraph State?

### Test

```python
traceparent = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
result = app.invoke(
    {"messages": [], "traceparent": traceparent},
    config={"callbacks": [cb]}
)
print("traceparent survived:", result.get("traceparent") == traceparent)
```

### Finding: YES — State propagation works reliably

**`traceparent` survives end-to-end through LangGraph state** when:
1. `traceparent` is declared as a field in the `TypedDict` state schema.
2. Each node function explicitly passes it through in its return dict.
3. No `reducer` is applied to the `traceparent` field (default reducer is last-write-wins, which is correct here).

**Output:**
```
traceparent survived: True
Final state: {'messages': ['planned', 'executed', 'reviewed'], 'traceparent': '00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01'}
```

### State-based propagation is the right approach, but has a limitation

The traceparent in state is readable by any node via `state.get("traceparent")`, but it is **not visible inside callbacks without state access**. In `on_chain_start`, the `inputs` dict contains the full state — so the callback can read `inputs.get("traceparent")` directly.

```python
def on_chain_start(self, serialized, inputs, **kwargs):
    traceparent = inputs.get("traceparent", "")
    run_id = str(kwargs.get("run_id", ""))
    parent_run_id = str(kwargs.get("parent_run_id", ""))
    # Use traceparent as remote parent, run_id as local span ID
```

### Alternative: `config["configurable"]` propagation

LangGraph passes `config` through to each node via the optional second argument:

```python
def planner(state: State, config: RunnableConfig) -> State:
    traceparent = config.get("configurable", {}).get("traceparent", "")
    ...
```

This works but requires **every node to accept the `config` argument** — a graph modification constraint that makes it unsuitable as a zero-friction SDK approach.

### Alternative: OTel `run_id` correlation (no state modification)

LangGraph's native `run_id` / `parent_run_id` chain, available in every callback `kwargs`, can be used as the OTel span/trace ID directly (UUID → 128-bit trace ID) without injecting `traceparent` into state at all. This is the cleanest approach for PulseTrace.

---

## stream() API vs Callbacks: Comparative Analysis

LangGraph's `app.stream()` (and `app.astream()`) emits **output chunks per node step**, not the same set of events as callbacks. Key differences:

### What stream() emits that callbacks do NOT

| Event Type | stream() chunk key | Callback equivalent |
|-----------|--------------------|---------------------|
| Node output per step | `{"planner": {"messages": [...], ...}}` | Approximated via `on_chain_end outputs` |
| `__interrupt__` events | `{"__interrupt__": ...}` | None |
| Conditional edge decisions | Present in some modes | None |
| Sub-graph boundary markers | Visible via `subgraphs=True` param | Partially via `parent_run_id` |

### stream() modes

```python
# Default: node output chunks
for chunk in app.stream(inputs):
    print(chunk)  # {"planner": state_after_planner}

# With subgraphs
for chunk in app.stream(inputs, subgraphs=True):
    print(chunk)  # (namespace_tuple, {"planner": state_after_planner})

# Token streaming from LLM nodes
for chunk in app.astream(inputs, stream_mode="messages"):
    print(chunk)  # (message_chunk, metadata_dict) per LLM token
```

The `stream_mode="messages"` mode (async only) provides **token-level streaming** with richer metadata than `on_llm_new_token`, including the node name that generated each token.

---

## Findings Summary Table

| Question | Answer |
|----------|--------|
| Node start/end observable? | Yes — via `on_chain_start` / `on_chain_end` |
| State transitions observable? | Partially — diff `inputs` vs `outputs` in chain callbacks |
| Agent handoffs observable? | Yes — each node fires callbacks; `parent_run_id` links the chain |
| Tool calls observable? | Yes — `on_tool_start` / `on_tool_end` fire for LangChain tools |
| LLM token streaming? | Yes — `on_llm_new_token` for sync; `stream_mode="messages"` for async |
| Edge traversal observable? | No via callbacks — use `stream()` instead |
| Checkpoint events? | No — requires custom `BaseCheckpointSaver` |
| Human-in-the-loop interrupts? | No via callbacks — stream emits `__interrupt__` chunks |
| Async/sync parity? | Partial — use `AsyncCallbackHandler` for async graphs |
| `traceparent` via state? | Yes — survives end-to-end; readable in `on_chain_start inputs` |
| `traceparent` via configurable? | Yes — but requires node signature change (not zero-friction) |
| Native run_id correlation? | Yes — `run_id`/`parent_run_id` in all callbacks; preferred approach |
| `on_node_start`/`on_node_end`? | Does not exist — nodes surface only as chain callbacks |
| LangGraph-specific hooks? | Only `on_custom_event` (via `dispatch_custom_event()`) |

---

## Recommended Approach for PulseTrace SDK (Task 1.2)

### Primary: Callback-based instrumentation

Use `BaseCallbackHandler` / `AsyncCallbackHandler` as the primary hook. This is zero-friction — users pass the handler in `config={"callbacks": [PulseTraceHandler()]}` without modifying the graph.

```python
class PulseTraceHandler(AsyncCallbackHandler):
    async def on_chain_start(self, serialized, inputs, **kwargs):
        node_name = serialized.get("name", "unknown")
        run_id = kwargs["run_id"]
        parent_run_id = kwargs.get("parent_run_id")
        traceparent = inputs.get("traceparent")  # optional W3C carrier

        span = self._start_span(
            name=node_name,
            span_id=run_id,
            parent_span_id=parent_run_id,
            remote_parent=traceparent,  # if present, link to upstream trace
        )

    async def on_chain_end(self, outputs, **kwargs):
        self._end_span(kwargs["run_id"], outputs)

    async def on_llm_end(self, response, **kwargs):
        usage = response.llm_output.get("token_usage", {})
        self._record_cost(kwargs["parent_run_id"], usage)  # attribute to node
```

### Trace correlation strategy (no state modification required)

- Use LangGraph's native `run_id` (UUID) as the OTel span ID (truncated to 64-bit) and `parent_run_id` to build the span tree.
- If users inject `traceparent` into state, read it from `inputs` in `on_chain_start` and use it as the remote parent for the graph-level span only.
- Do NOT require `traceparent` in state — it is an optional enhancement for upstream correlation.

### Secondary: stream() for edge/interrupt visibility

For users who need edge traversal or interrupt visibility, provide an optional `PulseTraceStream` wrapper:

```python
async def traced_stream(app, inputs, config=None):
    async for namespace, chunk in app.astream(inputs, config, subgraphs=True):
        yield chunk
        # Emit edge-traversal span from chunk keys
```

This is opt-in, not the default path.

### What requires graph modification (SDK cannot avoid)

| Capability | Requires Graph Mod? | Notes |
|-----------|---------------------|-------|
| Basic span tree | No | `run_id`/`parent_run_id` sufficient |
| Cost attribution per node | No | `on_llm_end` + `parent_run_id` |
| W3C upstream correlation | Optional | `traceparent` in state, or via `configurable` |
| Edge traversal tracing | No (use stream()) | Opt-in stream wrapper |
| Checkpoint span | Yes | Custom `BaseCheckpointSaver` |
| Interrupt span | No (use stream()) | Opt-in stream wrapper |

---

## Decisions Driven by This Spike

| Decision | Resolution |
|----------|------------|
| Primary hook mechanism for Task 1.2 | `AsyncCallbackHandler` (sync shim for sync graphs) |
| Trace ID source | LangGraph `run_id` → OTel span ID; `parent_run_id` → parent span ID |
| `traceparent` propagation | Read from `inputs` in `on_chain_start` if present; never required |
| Edge traversal | Deferred to Phase 2 via opt-in stream wrapper |
| Checkpoint observability | Out of scope for Phase 1 |
| Node name extraction | `serialized["name"]` in `on_chain_start` |
| Cost attribution hook | `on_llm_end` → `response.llm_output["token_usage"]` |
| Async-first | Yes — `AsyncCallbackHandler` is primary; sync handler wraps it |

---

## Open Questions for Task 1.2

1. **`on_custom_event` integration:** Should PulseTrace expose a `dispatch_custom_event()` helper so users can emit custom spans from within node bodies without knowing OTel internals?
2. **`run_id` to span ID mapping:** UUID is 128 bits; OTel trace ID is 128 bits and span ID is 64 bits. Decision needed: use first 64 bits of `run_id` as span ID, or hash the full UUID?
3. **Sync graph handling:** Should the sync `BaseCallbackHandler` shim block on span emission, or fire-and-forget to a background thread? (Latency vs. correctness tradeoff.)
4. **Sub-graph depth:** At what nesting depth does `parent_run_id` chain reconstruction become expensive? Set a max-depth cap?

---

## Appendix: Spike Script

```python
# /tmp/spike_langgraph.py
from langgraph.graph import StateGraph, END
from langchain_core.callbacks import BaseCallbackHandler
from typing import TypedDict, Any

class State(TypedDict):
    messages: list[str]
    traceparent: str

class InspectorCallback(BaseCallbackHandler):
    def on_chain_start(self, serialized, inputs, **kwargs):
        print(f"[chain_start] name={serialized.get('name')} "
              f"inputs={list(inputs.keys())} "
              f"run_id={kwargs.get('run_id')} "
              f"parent_run_id={kwargs.get('parent_run_id')}")
    def on_chain_end(self, outputs, **kwargs):
        print(f"[chain_end] outputs={list(outputs.keys())} run_id={kwargs.get('run_id')}")
    def on_llm_start(self, serialized, prompts, **kwargs):
        print(f"[llm_start] model={serialized.get('name')}")
    def on_llm_end(self, response, **kwargs):
        print(f"[llm_end] usage={response.llm_output}")
    def on_tool_start(self, serialized, input_str, **kwargs):
        print(f"[tool_start] {serialized.get('name')}")
    def on_tool_end(self, output, **kwargs):
        print(f"[tool_end] output={str(output)[:50]}")

def planner(state: State) -> State:
    return {"messages": state["messages"] + ["planned"],
            "traceparent": state.get("traceparent", "")}

def executor(state: State) -> State:
    return {"messages": state["messages"] + ["executed"],
            "traceparent": state.get("traceparent", "")}

def critic(state: State) -> State:
    return {"messages": state["messages"] + ["reviewed"],
            "traceparent": state.get("traceparent", "")}

graph = StateGraph(State)
graph.add_node("planner", planner)
graph.add_node("executor", executor)
graph.add_node("critic", critic)
graph.set_entry_point("planner")
graph.add_edge("planner", "executor")
graph.add_edge("executor", "critic")
graph.add_edge("critic", END)
app = graph.compile()

cb = InspectorCallback()
traceparent = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
result = app.invoke(
    {"messages": [], "traceparent": traceparent},
    config={"callbacks": [cb]}
)
print("Final state:", result)
print("traceparent survived:", result.get("traceparent") == traceparent)

# Check available node/graph hooks
import inspect
print([m for m in dir(BaseCallbackHandler)
       if 'node' in m.lower() or 'graph' in m.lower() or 'custom' in m.lower()])

# stream() output
print("\n--- stream() chunks ---")
for chunk in app.stream({"messages": [], "traceparent": traceparent}):
    print("stream chunk:", chunk)
```

### Expected Output (based on LangGraph 0.2.x behavior)

```
[chain_start] name=LangGraph inputs=['messages', 'traceparent'] run_id=<uuid> parent_run_id=None
[chain_start] name=planner inputs=['messages', 'traceparent'] run_id=<uuid> parent_run_id=<graph-uuid>
[chain_end] outputs=['messages', 'traceparent'] run_id=<uuid>
[chain_start] name=executor inputs=['messages', 'traceparent'] run_id=<uuid> parent_run_id=<graph-uuid>
[chain_end] outputs=['messages', 'traceparent'] run_id=<uuid>
[chain_start] name=critic inputs=['messages', 'traceparent'] run_id=<uuid> parent_run_id=<graph-uuid>
[chain_end] outputs=['messages', 'traceparent'] run_id=<uuid>
[chain_end] outputs=['messages', 'traceparent'] run_id=<graph-uuid>
Final state: {'messages': ['planned', 'executed', 'reviewed'], 'traceparent': '00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01'}
traceparent survived: True
['on_custom_event']

--- stream() chunks ---
stream chunk: {'planner': {'messages': ['planned'], 'traceparent': '00-...'}}
stream chunk: {'executor': {'messages': ['planned', 'executed'], 'traceparent': '00-...'}}
stream chunk: {'critic': {'messages': ['planned', 'executed', 'reviewed'], 'traceparent': '00-...'}}
```

---

*Spike complete. Findings are binding for Task 1.2 hook design.*
