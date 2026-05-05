# 01 — Overview: What Is PulseTrace?

## The One-Sentence Answer

PulseTrace is a **self-hosted, open-source observability platform** purpose-built for production multi-agent AI systems — it tells you exactly what your agents are doing, why they're failing, and how much they're costing, without sending a single byte of your data to an external LLM.

## The Problem PulseTrace Solves

Modern AI applications increasingly rely on **multi-agent architectures** — systems where multiple AI agents collaborate, hand off tasks, call tools, and reason over shared context. Frameworks like LangGraph, AutoGen, CrewAI, and the OpenAI Agents SDK make building these systems accessible, but **operating them in production** exposes a set of failure modes that traditional APM tools (Datadog, New Relic, etc.) cannot detect:

1. **Agents get stuck in loops.** Agent A hands off to Agent B, which hands back to Agent A. This repeats indefinitely, burning tokens and money. Traditional monitoring sees HTTP 200s — everything looks "fine."
2. **Failures cascade silently.** One agent produces a bad output. Downstream agents consume it without complaint, producing subtly wrong results. By the time a human notices, the entire trace is corrupted.
3. **Cost attribution is invisible.** A single workflow might invoke GPT-4o, Claude, and Gemini across six agents. Without per-agent token tracking, you cannot answer "which agent is responsible for 60% of our LLM spend?"
4. **Quality degrades gradually.** Session after session, an agent's outputs drift — becoming less faithful, more repetitive, or semantically hollow. Traditional metrics (latency, error rate) stay green while quality erodes.
5. **Protocol boundaries are opaque.** When agents communicate via MCP (Model Context Protocol) or A2A (Agent-to-Agent), trace context gets lost at the boundary. You cannot see the full picture.
6. **Shared state causes invisible bugs.** Agents reading stale context, writing conflicting values, or missing expected keys — these failures are silent and extremely hard to reproduce.

PulseTrace was designed from the ground up to detect and surface all of these failure modes.

## Why Not Just Use an Existing Tool?

There are observability platforms for LLM applications — LangSmith, Langfuse, Arize, Helicone, and others. PulseTrace differentiates on three architectural commitments that make it unique for the multi-agent use case:

### 1. Cost-Efficient Hybrid Evaluation (No LLM-as-Judge by Default)

Most platforms that evaluate output quality rely on "LLM-as-judge" — sending outputs to GPT-4 or Claude for scoring. This is expensive, slow, and requires data egress. PulseTrace inverts this: **60–80% of evaluations run on local models or deterministic algorithms**. The evaluation engine has four tiers:

- **Tier 1 (Deterministic):** JSON schema validation, token z-scores, SHA-256 state hashing, isolation forests. Latency: <1ms.
- **Tier 2 (Embeddings):** Sentence transformer models (MiniLM, mpnet) running locally. Latency: 5–15ms.
- **Tier 3 (NLI + Fact-Checking):** DeBERTa and MiniCheck models running on CPU. Latency: 20–80ms.
- **Tier 4 (LLM Fallback):** User-provided external LLM, opt-in only, for tasks local models genuinely cannot handle.

This means you get semantic quality evaluation that runs entirely within your infrastructure — no data egress, no per-evaluation API cost, and compatible with air-gapped deployments.

### 2. Framework-Agnostic Instrumentation

PulseTrace does not bet on a single framework. It ships SDKs for LangGraph, AutoGen, CrewAI, the OpenAI Agents SDK, and a generic core SDK for custom frameworks. All SDKs emit the same **OpenTelemetry-native spans** following the GenAI SIG semantic conventions. The analysis layer sees a unified "agent graph" regardless of which framework generated the data.

This means a single PulseTrace deployment can observe a heterogeneous fleet where some teams use LangGraph and others use AutoGen — and even trace handoffs between them.

### 3. Single-Command Self-Hosted Deployment

The entire stack — database, message bus, collector, analyzer, evaluation engine, API server, and dashboard — ships as a Docker Compose bundle. `docker compose --profile full up` and you have a running observability platform. No Kubernetes required for small/medium deployments, no SaaS signup, no vendor lock-in.

## Who Is PulseTrace For?

- **AI engineering teams** building production multi-agent systems who need to understand agent behavior, detect failures, and control costs.
- **Platform/infrastructure teams** responsible for operating agent workloads at scale who need observability without data egress.
- **Security-conscious organizations** (healthcare, finance, defense) that require air-gapped deployments with zero external API calls.
- **Individual developers and researchers** building complex agent architectures who want to understand what their agents are actually doing.

## The Seven Failure Modes

PulseTrace's detection capabilities map to seven specific failure modes, each with a defined detection mechanism:


| #   | Failure Mode              | What Goes Wrong                                            | How PulseTrace Detects It                                              |
| --- | ------------------------- | ---------------------------------------------------------- | ---------------------------------------------------------------------- |
| 1   | Inter-agent communication | Agents communicate but you can't see who said what to whom | SDK callbacks capture every handoff as an OTel span                    |
| 2   | Loops & deadlocks         | Agents cycle endlessly (A→B→A) burning tokens              | DFS cycle detection + SHA-256 state hashing + MiniLM cosine similarity |
| 3   | Cascading failures        | One bad output corrupts downstream agents                  | BFS root-cause attribution through error propagation graphs            |
| 4   | Cost overruns             | Token spend exceeds budget invisibly                       | Per-span token counting and arithmetic cost attribution                |
| 5   | Session degradation       | Quality erodes gradually across a session                  | CUSUM change-point detection + isolation forest anomaly detection      |
| 6   | Protocol boundary opacity | Traces break at MCP/A2A boundaries                         | W3C traceparent propagation + schema compliance validation             |
| 7   | Shared state failures     | Agents read stale or conflicting context                   | Context write/read/miss event tracking with state snapshots            |


## Project Status and Phases

PulseTrace is structured in three development phases:

- **Phase 1 (Core, Months 1–5):** All five framework SDKs, collector (Python placeholder → Go → Rust), agent graph analyzer, Tier 1–2 evaluation engine, TimescaleDB + Redis storage, FastAPI server, React dashboard, Docker Compose deployment.
- **Phase 2 (Advanced, Months 5–10):** Full MCP/A2A server-side tracing, quality-based circuit breaking, Tier 3 NLI evaluation, Tier 4 LLM fallback, billing infrastructure.
- **Phase 3 (Enterprise/RAG, Months 10–16):** RAG faithfulness pipeline, AISPM security governance, eBPF kernel-level sidecar, ClickHouse migration, shared state debugging.

---

**Next:** [02 — Tech Stack](02-tech-stack.md) — the languages, frameworks, and tools that make PulseTrace work.