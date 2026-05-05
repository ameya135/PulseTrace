# 11 — Glossary of Terms & Concepts

This glossary defines every key term, concept, and abbreviation used in PulseTrace. If someone asks you "what is X?", this is your reference.

---

## A

**A2A (Agent-to-Agent Protocol)**
An emerging standard for inter-agent communication across different frameworks. PulseTrace traces A2A boundaries by parsing extended `traceparent` headers with a `;fw=<framework>` suffix, enabling cross-framework graph visualization. See `sdks/pulsetrace-mcp-server/src/pulsetrace_mcp_server/a2a.py`.

**Agent**
An autonomous unit within a multi-agent system that can reason, make decisions, call tools, and communicate with other agents. In PulseTrace, agents are identified by `agent_id` and have a `role` (planner, executor, critic, etc.). Each agent is a node in the agent graph.

**Agent Graph**
A directed graph where nodes are agents and edges are interactions (handoffs, tool calls, messages). PulseTrace builds this graph in real-time from incoming spans and runs topological analysis (cycle detection, cascade attribution) on it. Stored as JSONB in the `agent_graphs` table and cached as JSON in Redis at `pt:graph:{session_id}`.

**AISPM (AI Security Posture Management)**
A security framework that quantifies the risk of each agent based on tool access, error patterns, cost behavior, and blast radius. PulseTrace's AISPM produces a 0–1000 risk score and evaluates configurable policies. See `aispm/` directory.

**Air-Gap Deployment**
Running PulseTrace without any outbound internet access. All ML models are bundled in container images. No API calls, no telemetry, no model downloads. Enabled by default — you have to explicitly configure external services (Tier 4 LLM, webhooks) to create outbound traffic.

---

## B

**BatchExporter**
A decorator around `OTLPHTTPExporter` that adds background threading, queue-based batching, and retry logic. Spans are queued and flushed in batches (by size or timer) to reduce network overhead. See `sdks/pulsetrace-core/src/pulsetrace_core/exporter.py`.

**BFS (Breadth-First Search)**
Graph traversal algorithm used for **cascading failure attribution**. When an agent fails, BFS traverses backward through the graph to find the root cause. See `analyzer/algorithms/bfs.py`.

**Blast Radius**
The number of downstream agents affected if a given agent is compromised or produces bad output. Estimated via forward BFS on the agent graph. Part of the AISPM module.

---

## C

**Circuit Breaker**
An automated protection mechanism. When a configurable condition is met (loop detected, cost exceeded, quality dropped), the circuit breaker triggers an action: halt the trace, pause and alert, or reroute to a fallback. See `eval/circuit_breaker_engine.py`, `api/routers/circuit_breakers.py`.

**CUSUM (Cumulative Sum)**
A statistical change-point detection algorithm. PulseTrace uses CUSUM to detect gradual quality degradation within a session — it computes a cumulative sum of deviations from the mean evaluation score and flags when the sum exceeds a threshold, indicating a statistically significant shift.

**ContextEvent**
A Pydantic model representing a write, read, or miss on shared agent context. Includes key name, operation type, SHA-256 hash, size, and optional value preview. Used for shared state debugging. See `sdks/pulsetrace-core/src/pulsetrace_core/models.py`.

**Collector**
The ingestion gateway that receives OTLP spans from user applications and publishes them to Redis Streams. Three implementations: Go (production), Rust (optional high-performance), Python (placeholder). See `collector/` directory.

---

## D

**DFS (Depth-First Search)**
Graph traversal algorithm used for **topological loop detection**. DFS with a recursion stack detects directed cycles in the agent graph. See `analyzer/algorithms/dfs.py`.

**Drift Detection**
Monitoring for gradual changes in agent behavior over a session. PulseTrace uses sentence embeddings + CUSUM to detect when an agent's outputs drift semantically from its baseline. See `eval/tier2/drift.py`.

**Dual Writer**
A component that writes data to both TimescaleDB (primary) and ClickHouse (secondary) simultaneously. ClickHouse failures never block the primary write. Used during the storage migration phase. See `storage/dual_writer.py`.

---

## E

**eBPF (Extended Berkeley Packet Filter)**
A Linux kernel technology for running sandboxed programs at kernel tracepoints. PulseTrace uses eBPF to capture syscalls (file access, network connections, process execution) made by agent workloads, correlating them with application-level traces. See `ebpf/` directory.

**Entailment**
A Natural Language Inference (NLI) task: does the hypothesis (agent output) logically follow from the premise (agent input)? PulseTrace uses DeBERTa-v3-base for entailment evaluation in Tier 3. See `eval/tier3/entailment.py`.

**Evaluation Result**
The output of running a span through the evaluation pipeline. Contains: score (0–1), confidence (0–1), verdict (pass/warn/fail/unknown), tier used, latency, and a boolean `llm_call_made` (always false for Tiers 1–3).

---

## F

**Faithfulness**
Whether an agent's output is grounded in its input/source documents. Evaluated at Tier 3 using MiniCheck-Flan-T5-Large for claim-level fact-checking. Also part of the RAG faithfulness pipeline.

**FSM (Finite State Machine)**
A model of session health with states: healthy, degraded, failing, ended. Transitions are triggered by quality drops, stalls, recoveries, and session completion. See `analyzer/algorithms/fsm.py`.

---

## G

**GenAI SIG Semantic Conventions**
OpenTelemetry's standard attribute naming for generative AI operations. PulseTrace follows these conventions for span attributes (e.g., `gen_ai.usage.input_tokens`, `gen_ai.request.model`), ensuring interoperability with other OTel-compatible tools.

---

## H

**Handoff**
When one agent delegates work to another agent. In PulseTrace, handoffs are captured as spans with `operation_type="handoff"` and create edges in the agent graph.

**Hypertable**
A TimescaleDB feature that automatically partitions a table by time. PulseTrace's `spans`, `agent_events`, `workflow_traces`, and `evaluation_results` tables are hypertables, enabling efficient time-range queries and automatic data retention.

---

## I

**Isolation Forest**
An unsupervised machine learning algorithm for anomaly detection. PulseTrace uses it for multivariate outlier detection on span features (cost, tokens, duration). A span that is extreme on multiple dimensions simultaneously is flagged as anomalous. See `eval/tier1/isolation_forest.py`.

---

## L

**Loop Convergence**
When an agent produces outputs that are semantically identical (high cosine similarity) even though they're textually different. Detected by Tier 2 using MiniLM embeddings over a sliding window. See `eval/tier2/loop_convergence.py`.

---

## M

**MCP (Model Context Protocol)**
A protocol for AI agents to invoke external tools. PulseTrace traces MCP boundaries by injecting `traceparent` headers into outbound tool requests (client-side) and extracting them in the MCP server (server-side). See `sdks/pulsetrace-mcp-server/`.

**MiniLM (all-MiniLM-L6-v2)**
A 22MB sentence transformer model used for Tier 2 evaluations: loop convergence detection and semantic similarity. Fast (~5ms per pair), runs locally, no API calls.

**MiniCheck-Flan-T5-Large**
A 770MB text-to-text model for claim-level fact-checking. Given a claim and source documents, it generates "yes" or "no" for whether the claim is grounded. Used in Tier 3 and RAG faithfulness pipeline.

**mpnet (all-mpnet-base-v2)**
A 420MB sentence transformer model used for session-level drift detection and production quality baselines. Higher quality than MiniLM but slower (~15ms per pair).

---

## O

**OTLP (OpenTelemetry Protocol)**
The standard wire protocol for OpenTelemetry data. PulseTrace's collector accepts OTLP spans over gRPC (port 4317) and HTTP/JSON (port 4318). The SDK exports spans in OTLP format.

**Operational Alert**
A record in the `operational_alerts` table indicating a detected anomaly: loop, cascade failure, quality regression, cost overrun. Created by the analyzer and eval engine.

---

## P

**Plugin**
An extension point in PulseTrace. Three layers: SDK (SpanEmitter protocol), Collector (SpanProcessor interface), Dashboard (slot-based component registry).

---

## R

**RAG (Retrieval-Augmented Generation)**
An LLM pattern where relevant documents are retrieved and provided as context before generation. PulseTrace evaluates RAG quality using a four-component pipeline (BM25, cosine similarity, claim grounding, entity detection) without LLM calls.

**RBAC (Role-Based Access Control)**
PulseTrace's authorization model with four roles: viewer (read-only), member (read + ingest), admin (full access), owner (admin + billing). Enforced via `require_at_least(min_role)` dependency.

---

## S

**Session**
A logical grouping of traces representing a single user interaction or workflow execution. Identified by `session_id`. Quality metrics, drift detection, and FSM state are tracked at the session level.

**Slim Mode**
A deployment mode (`PULSETRACE_SLIM_MODE=true`) that disables external service integration (Stripe, telemetry) and model loading. For teams that want tracing without evaluation or billing.

**Span**
The fundamental data unit in PulseTrace. Represents a single agent operation: one LLM call, one tool invocation, one handoff. Contains timing, token counts, cost, status, and optional payloads.

**SpanEmitter (Protocol)**
The SDK-level plugin interface. Any class implementing `on_agent_start`, `on_message`, `on_tool_call`, `on_agent_end` is a valid span emitter.

**SpanProcessor (Interface)**
The collector-level plugin interface (Go). Any struct implementing `OnSpan(ctx, span) error` and `Name() string` can process spans in the collector pipeline.

---

## T

**Tier 1 / Tier 2 / Tier 3 / Tier 4**
The four evaluation tiers in PulseTrace's hybrid evaluation engine:
- **Tier 1**: Deterministic — schema validation, token z-scores, SHA-256 hashing, isolation forest. <1ms.
- **Tier 2**: Lightweight embeddings — MiniLM/mpnet cosine similarity, drift detection. 5–15ms.
- **Tier 3**: NLI + fact-checking — DeBERTa entailment, MiniCheck faithfulness. 20–80ms.
- **Tier 4**: External LLM fallback — GPT-4o, Claude, etc. 500ms–3s. Opt-in.

**Trace**
A complete execution path through the system, composed of multiple spans linked by `trace_id`. A single user request might generate a trace with spans from 5 different agents.

**TraceContext**
A dataclass holding `trace_id`, `span_id`, `session_id`, `parent_span_id`. Implements W3C `traceparent` formatting and parsing for cross-boundary propagation.

**traceparent**
A W3C standard HTTP header for distributed trace propagation: `00-{trace_id}-{parent_span_id}-{flags}`. PulseTrace injects this into outbound MCP/A2A requests and extracts it on the server side.

---

## W

**Workflow Trace**
An aggregated summary of a complete trace: total cost, total tokens, agent count, span count, duration, status, and failure mode. Stored in the `workflow_traces` hypertable.

---

## Z

**Z-Score**
A statistical measure of how many standard deviations a value is from the mean. PulseTrace computes z-scores on token counts per agent to detect anomalous token usage (e.g., an agent suddenly using 10x more tokens than usual). See `eval/tier1/token_stats.py`.
