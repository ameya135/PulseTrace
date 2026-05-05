# 04 — Features & Capabilities

This section describes what PulseTrace does from a **user and operator perspective** — what you see, what you can act on, and why each capability exists.

---

## 1. Multi-Framework Agent Instrumentation

### What It Does
PulseTrace provides drop-in instrumentation for five agent frameworks via dedicated SDK packages:

- **`pulsetrace-core`** — Generic/custom agents. Manual context manager for any Python code.
- **`pulsetrace-langgraph`** — LangGraph state graphs. Hooks into `add_node` callbacks.
- **`pulsetrace-autogen`** — AutoGen `ConversableAgent` reply hooks and group chat.
- **`pulsetrace-crewai`** — CrewAI `Task` and `Crew` lifecycle events.
- **`pulsetrace-openai-agents`** — OpenAI Agents SDK `Runner` and `Agent` hooks.

### Why This Matters
Without instrumentation, a multi-agent system is a black box. You see "the system produced output X" but not "Agent A called GPT-4o, handed off to Agent B, which called a tool, which timed out, causing Agent C to receive incomplete context." PulseTrace makes every step visible as a structured span with timing, token counts, cost, and payload data.

### How It Works
Each SDK wraps framework-specific lifecycle events (agent start, agent end, message send, tool call, handoff) and emits them as **OpenTelemetry spans** with PulseTrace-specific attributes (`pt.agent.id`, `pt.agent.role`, `gen_ai.usage.input_tokens`, etc.). The spans flow over OTLP HTTP/gRPC to the collector.

The key design constraint: **zero framework modification**. The SDKs use only publicly documented hooks and callbacks. If a framework removes a hook in a future version, the SDK gracefully degrades rather than breaking the user's application.

---

## 2. Agent Graph Visualization (Live)

### What It Does
The dashboard renders a **real-time interactive graph** of agent interactions. Nodes represent agents (color-coded by evaluation score), edges represent handoffs and tool calls. Cycles are highlighted. The graph updates live via WebSocket as new spans arrive.

### Why This Matters
Multi-agent systems are inherently graph-shaped — agents hand off to each other, call tools, and form complex topologies. A flat trace timeline doesn't capture this structure. The agent graph lets you immediately see: "Agent A is in a loop with Agent B," or "all downstream agents depend on Agent C, which is failing."

### Where To Look
- Dashboard view: `dashboard/src/views/AgentGraph.tsx`
- Backend graph builder: `analyzer/graph.py`
- Graph algorithms: `analyzer/algorithms/dfs.py`, `analyzer/algorithms/bfs.py`
- API endpoint: `GET /api/v1/traces/{id}/graph`
- WebSocket: `WS /ws/graph/{session_id}`

---

## 3. Loop & Deadlock Detection (Three-Tier)

### What It Does
PulseTrace detects agent loops at three levels of sophistication:

1. **Topological loops (Tier 1):** DFS cycle detection on the directed agent graph. If Agent A → B → A exists as a path, it's flagged immediately. Complexity: O(V+E).

2. **Semantic stalls (Tier 1):** SHA-256 hashing of agent state. If an agent produces the same state hash N times in a row (same inputs, same outputs), it's stalling even if the graph path is different. Complexity: O(1) per span.

3. **Convergence detection (Tier 2):** MiniLM sentence embedding similarity. Even if outputs are textually different, if they're semantically identical (cosine similarity > 0.98), the agent is producing the same content with different words. Latency: ~5ms.

### Why Three Tiers
Simple loops (A→B→A) are caught instantly by DFS. But some loops are more subtle — an agent might call different paths but produce equivalent outputs each time (semantic stall). And some agents produce outputs that are textually different but semantically identical (convergence). Each tier catches a different class of loop that the previous tier misses.

### Where To Look
- DFS: `analyzer/algorithms/dfs.py` — `detect_cycles(edges)` function
- SHA-256: `analyzer/algorithms/sha256.py` — `compute_state_hash`, `detect_stall`
- Convergence: `eval/tier2/loop_convergence.py` — `LoopConvergenceDetector`
- Dashboard: `dashboard/src/views/LoopAlerts.tsx`

---

## 4. Cascading Failure Analysis

### What It Does
When an agent fails (error status, timeout, schema violation), PulseTrace traces backward through the agent graph to identify the **root cause**. It answers: "Agent D failed because Agent C gave it bad input, because Agent B timed out, because Agent A's tool call returned an error."

### Why This Matters
In a multi-agent system, the agent that visibly fails is often not the one that caused the problem. Without root-cause attribution, debugging requires manually reading through potentially hundreds of spans. PulseTrace automates this with BFS traversal over the error propagation graph.

### Where To Look
- BFS algorithm: `analyzer/algorithms/bfs.py` — `find_cascade_root(edges, failed_agent)`
- Evaluation: Tier 1 schema validator + Tier 2 embedding drift detect quality degradation before hard failures
- Dashboard: `dashboard/src/views/FailureAnalysis.tsx` — tree view of failure propagation

---

## 5. Per-Agent Cost Attribution

### What It Does
Every span records token counts (input and output) and the model used. PulseTrace computes USD cost per span using a static pricing table, then aggregates by agent, session, workflow, and time period. The dashboard shows: pie charts of cost distribution, daily cost trends, per-agent cost tables with routing recommendations.

### Why This Matters
Multi-agent systems can be expensive — a single workflow might invoke GPT-4o, Claude, and Gemini across six agents. Without per-agent attribution, you know your monthly LLM bill is $5,000 but not which agent is responsible for $3,000 of it. PulseTrace makes cost a first-class observable metric.

### Routing Recommendations
The agents API endpoint (`GET /api/v1/agents/{id}/history`) cross-references cost data with evaluation quality scores. If an agent is using GPT-4o but a cheaper model (GPT-4o-mini) achieves comparable quality scores, PulseTrace suggests the switch. See `api/pricing.py` for the pricing table and `api/routers/agents.py` for the recommendation logic.

---

## 6. Session-Level Degradation Detection

### What It Does
PulseTrace tracks quality metrics across an entire session using two statistical methods:

1. **CUSUM (Cumulative Sum) Change-Point Detection:** A classical statistical method that detects shifts in the mean of a time series. If evaluation scores for a session drift downward, CUSUM flags the change point — the exact moment quality started degrading.

2. **Isolation Forest Anomaly Detection:** A machine learning method that detects multivariate outliers. If a span has an unusual combination of high cost, high token count, and long duration, it's flagged as anomalous even if no single metric is extreme.

### Why This Matters
Quality degradation is often gradual. Each individual span might score "acceptable," but over a session, quality erodes. CUSUM detects this drift. Isolation forest catches individual outlier spans that might be early warning signs.

### Where To Look
- CUSUM + drift: `eval/tier2/drift.py` — `DriftDetector`
- Isolation forest: `eval/tier1/isolation_forest.py` — `IsolationForestEvaluator`
- Token z-scores: `eval/tier1/token_stats.py` — `TokenStatsEvaluator`
- Session FSM: `analyzer/algorithms/fsm.py` — `SessionFSM`
- Dashboard: `dashboard/src/views/SessionAnalytics.tsx` — CUSUM chart + FSM visualization

---

## 7. Hybrid Evaluation Engine (Tier 1–4)

### What It Does
Every span is evaluated through a tiered pipeline that starts cheap and escalates only when needed:

| Tier | Method | Latency | Cost | When It Runs |
|------|--------|---------|------|-------------|
| 1 | Schema validation, token z-scores, SHA-256 stalls, isolation forest | <1ms | Zero | Always |
| 2 | MiniLM/mpnet embeddings — loop convergence, semantic drift | 5–15ms | Zero (local models) | When Tier 1 is inconclusive |
| 3 | DeBERTa NLI entailment, MiniCheck fact-checking | 20–80ms | Zero (local models) | When Tier 2 is inconclusive, opt-in |
| 4 | External LLM (GPT-4o, Claude, etc.) | 500ms–3s | Per-query API cost | When lower tiers fail, opt-in |

### Why This Design
The key insight: **most evaluations don't need an LLM**. A span with status "error" is obviously bad (Tier 1). A span whose output is 98% similar to the previous output is clearly looping (Tier 2). Only genuinely ambiguous cases — "is this output factually correct?" — need heavy machinery. By running cheap checks first and escalating only when needed, PulseTrace achieves 60–80% cost reduction versus LLM-as-judge approaches.

### Where To Look
- Pipeline orchestration: `eval/pipeline.py` — `EvalPipeline.evaluate`
- Each tier: `eval/tier1/`, `eval/tier2/`, `eval/tier3/`, `eval/tier4/`
- Configuration: `PULSETRACE_EVAL_TIER_MAX` environment variable

---

## 8. MCP/A2A Cross-Boundary Tracing

### What It Does
When agents communicate via MCP (Model Context Protocol) or A2A (Agent-to-Agent protocol), PulseTrace propagates trace context across the boundary using W3C `traceparent` headers. The MCP server instrumentation library validates tool invocations against the capability manifest (JSON Schema).

### Why This Matters
MCP and A2A are emerging standards for agent interoperability. Without trace propagation, you lose visibility at the boundary — you see "Agent A called MCP tool X" but not what happened inside the MCP server. PulseTrace bridges this gap.

### Where To Look
- Client-side trace injection: `sdks/pulsetrace-core/src/pulsetrace_core/tracer.py` — `start_mcp_span`
- Server-side tracing: `sdks/pulsetrace-mcp-server/src/pulsetrace_mcp_server/server_tracer.py`
- A2A delegation: `sdks/pulsetrace-mcp-server/src/pulsetrace_mcp_server/a2a.py`
- Schema validation: `sdks/pulsetrace-mcp-server/src/pulsetrace_mcp_server/capability.py`

---

## 9. Circuit Breaker Engine

### What It Does
Configurable rules that trigger automatic actions when failure conditions are met:

- **Loop trigger:** Any tier of loop detection fires → halt, pause, or reroute.
- **Cost overrun:** Cumulative trace cost exceeds budget → halt.
- **Stall:** Agent produces no output for N seconds → alert.
- **Error rate:** Error span ratio exceeds threshold → halt.
- **Quality threshold:** Evaluation score drops below threshold for N consecutive outputs → halt.

Actions: `halt` (stop the trace), `pause_and_alert` (notify via webhook), `reroute` (switch to fallback graph).

### Why This Matters
Detection without action is a dashboard you check after the damage is done. Circuit breakers turn observability into automated protection — a loop detected at 2 AM triggers a Slack webhook and halts the trace before it burns $500 in tokens.

### Where To Look
- Engine: `eval/circuit_breaker_engine.py`
- API CRUD: `api/routers/circuit_breakers.py`
- DB schema: `infra/db/migrations/002_circuit_breakers.sql`

---

## 10. Shared State Debugging (Memory Map)

### What It Does
Tracks every write, read, and miss on shared agent context. The dashboard shows an **agent × context key matrix** — which agents wrote to which keys, which agents read from them, and where misses occurred. A timeline view shows the chronological sequence of context operations.

### Why This Matters
Shared state is one of the most difficult debugging surfaces in multi-agent systems. Agent A writes a value to context, Agent B reads it 50ms later, but Agent C has already overwritten it. Without explicit tracking, these bugs are invisible. PulseTrace makes every context operation a first-class event.

### Where To Look
- Event model: `sdks/pulsetrace-core/src/pulsetrace_core/models.py` — `ContextEvent`
- Tracker: `sdks/pulsetrace-core/src/pulsetrace_core/context_tracker.py`
- Dashboard: `dashboard/src/views/MemoryMap.tsx`
- API: `api/routers/context_events.py`

---

## 11. AISPM (AI Security Posture Management)

### What It Does
Computes a **0–1000 risk score** for each agent based on: tool access patterns, error rates, cost behavior, evaluation quality, and blast radius (how many downstream agents are affected if this agent is compromised). A policy engine evaluates rules (risk thresholds, tool count caps, scope allowlists) and returns allow/warn/halt decisions.

### Why This Matters
As AI agents gain access to tools (web browsing, code execution, database queries), they become security surfaces. AISPM answers: "If Agent X is compromised or behaves unexpectedly, what's the blast radius? Which tools does it have access to? Is it within policy?"

### Where To Look
- Risk scorer: `aispm/aispm/risk_scorer.py`
- Policy engine: `aispm/aispm/policy_engine.py`
- Blast radius: `aispm/aispm/blast_radius.py`
- API: `api/routers/aispm.py`
- Dashboard: `dashboard/src/views/AISPMRisk.tsx`

---

## 12. RAG Faithfulness Evaluation

### What It Does
For RAG (Retrieval-Augmented Generation) workloads, PulseTrace evaluates faithfulness without an LLM using a four-component pipeline:

1. **BM25 relevance scoring** — keyword overlap between query and retrieved chunks.
2. **Chunk cosine similarity** — embedding-based relevance using mpnet.
3. **Claim grounding** — MiniCheck-Flan-T5-Large verifies each claim against source documents.
4. **Entity hallucination penalty** — named entities in the output that don't appear in any source document are penalized.

Final score: weighted aggregate (50% claim-based, 25% cosine, 25% BM25).

### Where To Look
- Pipeline: `eval/rag/pipeline.py`
- Components: `eval/rag/bm25_scorer.py`, `eval/rag/chunk_similarity.py`, `eval/rag/claim_grounder.py`, `eval/rag/entity_detector.py`

---

## 13. Plugin Architecture (Three Layers)

PulseTrace is extensible at three layers:

1. **SDK Layer:** `SpanEmitter` protocol — implement the four callback methods to instrument any framework.
2. **Collector Layer:** `SpanProcessor` interface (Go) — register custom processors that run on every span before it hits Redis.
3. **Dashboard Layer:** Slot-based component registry — register React components into named extension points (`agent.detail.sidebar`, `trace.timeline.annotation`, `graph.node.overlay`, `dashboard.tab`).

---

**Next:** [05 — Data Flows](05-data-flows.md) — tracing how data moves through the system end-to-end.
