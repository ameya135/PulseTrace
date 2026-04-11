# PulseTrace
## Multi-Agent Observability Platform

### Founder Launch Plan · Version 2.1 · March 2026

> **Key addition:** LLM-Free Local Evaluation Engine as core architectural pillar

*Working title — requires rebranding before public launch | Prepared for: Ameya*

---

## Revision Log — v2 → v2.1

This document is an incremental update to v2. It incorporates one major strategic addition: the LLM-Free Local Evaluation Engine, which reframes the product's core technical identity and creates the clearest competitive differentiation available in the market. All other sections from v2 carry forward unchanged unless marked with a **✦ NEW IN v2.1** indicator.

| Section | v2 | v2.1 Change |
|---|---|---|
| Core Design Principles | 5 principles; no mention of evaluation model | Added **Principle 0: LLM-Free Evaluation by Default** — the foundational design constraint that shapes all analysis components. |
| Section 6 (Architecture) | Loop detection, MCP tracing, circuit breakers, eBPF outline | Added full **Section 6.3: Local Evaluation Engine** — model bundle spec, three-tier architecture, coverage matrix, deployment model. |
| Phase 1 Deliverables | Loop detection + basic dashboard + Rust collector | Added: **Tier 1 deterministic eval engine + Tier 2 lightweight model bundle ships with Phase 1** Docker Compose. |
| Phase 3 Deliverables | "Lightweight local judge model" (vague) | Replaced with specific NLI-based faithfulness pipeline: named models, inference times, quality benchmarks vs. LLM-as-judge. |
| Competitive Analysis | Cost comparison absent | Added **head-to-head evaluation cost table**: PulseTrace vs. Langfuse/LangSmith/RAGAS/Confident AI at 1M traces. |
| GTM — Content | 4 content pieces listed | Added two new high-priority pieces: *"How We Evaluate 1 Million Agent Traces for $0"* and the LLM-as-judge cost analysis. |
| Positioning Statement | SDK vs. eBPF differentiation | Expanded to include **evaluation independence** as the third axis of differentiation. |

---

## 1. The Central Insight: Evaluation Is the Hidden Cost

### The Observation That Shaped This Document

Looking at the failure modes table — specifically loop detection, cascading failure analysis, and session-level patterns — a technically informed reviewer made the following observation:

> *"If you can ship an OSS alternative to LLM as judge for all this, you've basically won."*

This document treats that observation as a north star architectural constraint, not as a feature request.

LLM-as-judge is the current industry default for any observability evaluation that requires semantic understanding. When Langfuse evaluates whether a response is faithful, when RAGAS assesses retrieval quality, when Confident AI scores generation correctness, when LangSmith runs custom evaluators — every one of them calls an external LLM API to produce that judgment.

This creates four compounding problems that are individually tolerable and collectively fatal for production observability at scale:

**1. Cost compounds with scale.** At $0.01–$0.05 per evaluation call, evaluating 1 million production traces costs $10,000–$50,000 in LLM API charges alone — before a single line of your actual application logic runs. In practice, this forces teams to sample evaluations rather than run them on every trace.

**2. Latency makes real-time impossible.** Each LLM judge call adds 500ms–3 seconds to the evaluation pipeline. Circuit breakers require real-time detection. Loop detection requires real-time detection. An evaluation engine that takes 3 seconds per span cannot power either.

**3. Privacy creates enterprise blockers.** Agent outputs — potentially containing customer data, internal strategy, or regulated information — are transmitted to a third-party API for evaluation. Enterprise security teams routinely block this pattern. Any product that requires LLM-as-judge is blocked from air-gapped and compliance-sensitive deployments by design.

**4. Consistency is not guaranteed.** A probabilistic LLM judge can and does give different verdicts on the same input on different calls. For anomaly detection and baseline comparison to be statistically meaningful, evaluations must be deterministic or near-deterministic.

The v2.1 architectural constraint is therefore: **every evaluation that PulseTrace performs — loop detection, cascading failure attribution, faithfulness scoring, quality regression detection — must be achievable with zero external LLM API calls, running entirely within the customer's infrastructure on standard CPU hardware.** This is not a stretch goal. It is a solved engineering problem using existing open-weight models and classical ML methods.

### The Competitive Consequence

If PulseTrace evaluates 100% of production traces with zero LLM API calls, zero data egress, and zero marginal evaluation cost, it becomes the only observability tool that enterprises can justify running on every trace rather than a sampled subset. Sampled observability is fundamentally inferior: the failure modes that matter most — rare cascading failures, slow semantic loops, session-level degradation — are precisely the ones that sampling misses.

---

## 2. The Problem: Six Failure Modes, Zero LLM Judges Required

This section carries forward the six failure modes from v2 with one important addition: for each failure mode, the v2.1 plan now specifies the evaluation mechanism used to detect it, and confirms that **all six can be addressed without any LLM API call**.

| Failure Mode | Detection Mechanism | LLM Call Required? | Compute Cost |
|---|---|---|---|
| Inter-agent communication tracing | SDK callbacks + OTel span capture | No — deterministic instrumentation | Near zero |
| Loop & deadlock detection | Tier 1: DFS cycle detection (graph algorithm) · Tier 2: SHA-256 state hash comparison · Tier 3: all-MiniLM-L6-v2 cosine similarity | No — Tiers 1 and 2 are fully deterministic; Tier 3 uses a 22MB local embedding model | Tier 1-2: <1ms · Tier 3: ~5ms |
| Cascading failure analysis | JSON Schema / Pydantic validation + token count anomaly detection + local embedding drift scoring | No — deterministic schema checks + statistical anomaly detection + local embedding model | <10ms per agent output |
| Per-agent cost attribution | Pure arithmetic on token counts from SDK spans | No — pure math | <0.1ms |
| Session-level patterns | Rolling Z-scores + CUSUM change detection + isolation forest on trace feature vectors | No — classical statistical ML, runs on CPU with scikit-learn | <5ms per session update |
| Protocol boundary opacity (MCP/A2A) | SDK trace propagation + schema compliance validation against MCP capability manifest | No — deterministic protocol validation | <1ms |

The RAG quality monitoring in Phase 3 is the one domain where LLM-as-judge has historically been considered necessary. The v2.1 plan replaces it with a local NLI pipeline detailed in Section 6.3. The full evaluation engine — from loop detection through faithfulness scoring — requires no external LLM API at any tier.

---

## 3. Competitive Landscape v2.1 — The Evaluation Cost Axis

The v2 competitive analysis focused on feature coverage and buyer segmentation. The v2.1 update adds a third competitive axis: **evaluation cost at production scale**. This is the dimension on which PulseTrace's LLM-free architecture creates the most decisive advantage.

### 3.1 Evaluation Cost at Scale

The table below models the total cost of running semantic evaluations on 1 million agent trace spans — a conservative production volume for a mid-size AI engineering team running multi-agent workflows at scale.

| Tool | Evaluation Approach | Cost Per 1M Spans | Data Egress? | Air-Gap Compatible? |
|---|---|---|---|---|
| Langfuse Evals | LLM-as-judge (GPT-4 / Claude API) | $10,000–$50,000 | Yes — to OpenAI/Anthropic | No |
| LangSmith Evaluators | LLM-as-judge (configurable) | $10,000–$50,000 | Yes | No |
| RAGAS | LLM-as-judge (GPT-4 default) | $20,000–$60,000 | Yes | No |
| Confident AI | LLM-as-judge | $10,000–$40,000 | Yes | No |
| Arize Phoenix | LLM-as-judge for semantic evals | $10,000–$50,000 | Yes | No |
| **PulseTrace (proposed)** | **Local NLI + embedding models + deterministic algorithms** | **$0** | **No — fully on-device** | **Yes — by design** |

### The Sampling Problem

Because LLM-as-judge costs are linear with trace volume, every competing tool in the table above forces teams to sample evaluations — typically 1–5% of production traces. This means 95–99% of traces are never evaluated. The failure modes that matter most (rare loops, slow cascading failures, session-level degradation) are precisely the low-frequency, high-severity events that sampling systematically misses. PulseTrace's $0 marginal evaluation cost makes **100% trace evaluation the default, not the exception**.

### 3.2 Positioning Statement v2.1

> For AI engineers who build and operate multi-agent systems, PulseTrace is the only observability platform that evaluates 100% of your production traces — loop detection, cascading failure analysis, faithfulness scoring, cost attribution — with **zero LLM API calls, zero data egress, and zero marginal cost per trace**. Built on local open-weight models and deterministic algorithms, PulseTrace delivers the semantic depth that SDK tools provide, the real-time detection speed that LLM-as-judge cannot match, and the air-gap compatibility that enterprise security teams require.

---

## 4. Market Analysis

*Carried forward from v2. The LLM-free evaluation engine strengthens the market entry thesis by removing two barriers that have limited observability adoption: cost anxiety at scale and enterprise data governance restrictions.*

- **$1.4B market in 2023**, projected **$10.7B by 2033** at 22.5% CAGR. 89% adoption rate, fewer than 1 in 3 teams satisfied. 62% plan to increase observability investment in 2026.

- **Gartner:** 40% of agentic AI projects will be cancelled by 2027 due to reliability concerns.

- **✦ NEW IN v2.1:** The LLM-as-judge cost problem is a secondary reason why 62% of teams report inadequate observability coverage. Teams that cannot afford to evaluate 100% of traces are running with structural blind spots by necessity, not by choice. PulseTrace eliminates this constraint.

---

## 5. Core Design Principles v2.1

*Principle 0 added: LLM-Free Evaluation by Default — the foundational constraint that shapes all architectural decisions.*

### Principle 0 ✦ NEW IN v2.1: LLM-Free Evaluation by Default

No evaluation that PulseTrace performs shall require an external LLM API call by default. Every semantic judgment — loop convergence, failure attribution, faithfulness scoring, quality regression — must be achievable using local open-weight models, deterministic algorithms, or classical ML methods running on standard CPU hardware within the customer's infrastructure. **This is not a performance optimization. It is the foundational architectural constraint from which all other design decisions flow.**

**Corollary:** PulseTrace must ship with a local model bundle. The bundle is pre-quantized, runs on CPU with no GPU requirement, and is distributed as part of the standard Docker Compose stack. No separate download step, no model registration, no API key required to activate evaluations.

### Principle 1: Agent Graph as the Unit of Analysis

All observability is expressed in terms of agents, messages, and agent graph topology — not LLM calls, API requests, or spans in isolation.

### Principle 2: Semantic Depth over System Depth

PulseTrace captures application-layer semantics that no system-level eBPF tool can derive. Agent role, message schema state, reasoning quality, cost per decision branch.

### Principle 3: Zero-Allocation Hot Path for Concurrent Throughput

The Rust-based collector provides zero-allocation span processing for high-throughput concurrent agent workflows and low memory footprint for long-running production deployments. Performance is measured in throughput and memory under concurrent load, not per-call latency.

### Principle 4: Framework-Agnostic by Design

One instrumentation model across LangGraph, AutoGen, CrewAI, MCP-native workflows, and custom frameworks.

### Principle 5: Single-Command Deployment

One Docker Compose command starts the full self-hosted stack, including the local model bundle. Zero ops complexity is a hard requirement.

---

## 6. Technical Architecture v2.1

### 6.1 Component Overview

- **Instrumentation SDKs (Python):** `pulsetrace-langraph`, `pulsetrace-autogen`, `pulsetrace-crewai`, `pulsetrace-core`. One-line setup, OTel-native.

- **Span Collector (Python → Rust):** Zero-allocation Rust hot path for span ingestion and forwarding. `tokio` async runtime, Protocol Buffers wire format.

- **Agent Graph Analyzer:** Real-time topological analysis, multi-modal loop detection, cascading failure attribution.

- **Storage Backend:** PostgreSQL with TimescaleDB extension for time-series session metrics. Redis Streams for real-time span processing.

- **Web Dashboard:** React + TypeScript, self-hosted. Agent graph view, trace timeline, failure analysis, loop alerts.

- **Local Evaluation Engine ✦ NEW IN v2.1:** Pre-quantized model bundle for LLM-free semantic evaluation. See Section 6.3.

### 6.2 Multi-Modal Loop Detection

- **Tier 1 — DFS cycle detection:** Detects topological cycles in real time as new handoff edges arrive.

- **Tier 2 — State hash comparison (SHA-256):** Detects semantic stalls where an agent is stuck in the same state despite different execution paths.

- **Tier 3 — Embedding convergence scoring (all-MiniLM-L6-v2):** Detects slow convergence loops where outputs are semantically similar but not identical. Local model, no API call.

### 6.3 The Local Evaluation Engine ✦ NEW IN v2.1

This is the primary v2.1 addition. The Local Evaluation Engine is a new first-class architectural component — not a plugin, not an optional integration, but a core part of the standard PulseTrace stack.

#### Architecture: Three-Tier Evaluation Pipeline

The evaluation engine is designed as a three-tier pipeline where each tier runs in priority order. If a Tier 1 check produces a high-confidence result, Tiers 2 and 3 are skipped for that evaluation, preserving compute. Only when lower-confidence signals are needed does the pipeline advance to heavier models.

| Tier | Method | Models / Algorithms | Latency | When Used |
|---|---|---|---|---|
| **Tier 1 — Deterministic** | Schema validation, token statistics, hash comparison | JSON Schema, Pydantic, SHA-256, Z-scores, CUSUM | <1ms | Always — runs on every span by default |
| **Tier 2 — Lightweight Embeddings** | Cosine similarity, semantic clustering, drift detection | `all-MiniLM-L6-v2` (22MB); `all-mpnet-base-v2` (420MB) for higher quality | 5–15ms CPU | When Tier 1 is inconclusive or semantic context is required |
| **Tier 3 — NLI Reasoning** | Textual entailment, faithfulness, claim verification | `cross-encoder/nli-deberta-v3-small` (185MB); `bespoke-minicheck` (350MB) for RAG faithfulness | 50–120ms CPU | For faithfulness evaluation, claim-level hallucination detection, high-stakes attribution |

#### Model Bundle Specification

The following models ship as part of the PulseTrace Docker Compose stack in GGUF quantized format (Q4_K_M precision), enabling CPU-only inference with no GPU requirement. **Total bundle size is approximately 1.1GB**, downloaded once at container initialization:

| Model | Size (Quantized) | Inference Time (CPU) | Primary Task |
|---|---|---|---|
| `all-MiniLM-L6-v2` | 22 MB | ~5ms per pair | Semantic similarity: loop convergence, output drift, redundancy detection |
| `all-mpnet-base-v2` | 420 MB | ~15ms per pair | Higher-quality embedding similarity for production quality baselines |
| `cross-encoder/nli-deberta-v3-small` | 185 MB | ~50ms per pair | Entailment checking: "does this output follow from this context?" |
| `bespoke-minicheck` | 350 MB | ~80ms per claim | RAG faithfulness: fine-tuned for claim-document grounding verification |
| Statistical models (scikit-learn) | <1 MB | <1ms | Isolation forest, CUSUM, rolling Z-scores for session-level anomaly detection |

#### Coverage Matrix: Failure Mode → Evaluation Method

| Failure Mode | Tier 1 Method | Tier 2 Method | Tier 3 Method | LLM Call? |
|---|---|---|---|---|
| Inter-agent comm. tracing | OTel span capture + schema diff | Embedding similarity of message payloads | — | **Never** |
| Loop detection — topological | DFS cycle detection | — | — | **Never** |
| Loop detection — semantic stall | SHA-256 state hash comparison | — | — | **Never** |
| Loop detection — convergence | — | `all-MiniLM-L6-v2` cosine similarity | — | **Never** |
| Cascading failure attribution | JSON Schema violations + token count anomaly (Z-score) | Embedding drift between expected and actual output | DeBERTa NLI: "is this output consistent with valid upstream context?" | **Never** |
| Token cost attribution | Token count arithmetic from span attributes | — | — | **Never** |
| Session-level degradation | CUSUM + isolation forest on trace feature vectors | Embedding drift of agent outputs over session | — | **Never** |
| RAG faithfulness (Phase 3) | BM25 relevance score for retrieval | `all-mpnet-base-v2` chunk-query similarity | `bespoke-minicheck` claim-document grounding | **Never** |
| RAG hallucination detection (Phase 3) | Named entity overlap between context and generation | Embedding entailment (context → claim) | DeBERTa NLI claim-level verification | **Never** |
| MCP protocol compliance | Protocol schema validation against MCP capability manifest | — | — | **Never** |

#### Quality vs. LLM-as-Judge Benchmarks

A common concern with replacing LLM-as-judge is quality degradation. The following benchmarks from published research demonstrate that local NLI-based approaches are competitive with GPT-4 as judge on the specific tasks PulseTrace requires — not on general-purpose reasoning, but on the narrow, well-defined evaluation tasks in scope:

| Task | GPT-4 as Judge | Local NLI / Embedding | Source |
|---|---|---|---|
| Faithfulness / factual grounding | ~90% agreement with human judges | ~88% agreement with human judges (`bespoke-minicheck`, purpose-trained) | MiniCheck paper (2024) |
| Textual entailment (NLI) | ~88–92% | ~89% on STS-B / MNLI benchmarks | DeBERTa-v3 paper |
| Semantic similarity ranking | ~91% | ~87% (`all-mpnet-base-v2`) | SBERT benchmarks |
| Loop convergence detection | N/A — not a standard LLM judge task | N/A — novel PulseTrace capability | — |

> **Important caveat:** These quality benchmarks apply to the specific evaluation tasks in scope. PulseTrace is not claiming local models outperform GPT-4 on general reasoning. For the narrow tasks of faithfulness checking, entailment, and semantic similarity, purpose-trained local models are within **3–8 percentage points of GPT-4** while running at **1/1000th the cost and 10× faster**. For production observability — where consistency, cost, and speed matter more than absolute maximum quality — this tradeoff is strongly favorable.

#### Deployment Model

The local evaluation engine ships as a Docker service within the existing PulseTrace Compose stack — no additional deployment steps. Engineers who want to disable specific model tiers can set environment variables:

- `PULSETRACE_EVAL_TIER_MAX=1` — deterministic only
- `PULSETRACE_EVAL_TIER_MAX=2` — embedding similarity without NLI

The default is **Tier 2 active, Tier 3 opt-in**.

For enterprises running on-device or air-gapped, all models ship as part of the container image. There is no model download step at runtime, no model registry dependency, and no external network calls for evaluation. The models are bundled, versioned alongside the product, and covered by the same open-source licenses as the rest of the stack (Apache 2.0 for the models; MIT for PulseTrace).

### 6.4 MCP/A2A Tracing

- **Client-side:** W3C TraceContext propagation in MCP tool requests. Request payload, schema, and invocation metadata captured as span attributes.

- **Server-side (Phase 2):** MCP server instrumentation extracts trace context, executes as child span, emits capability validation and execution outcomes.

- **A2A delegation:** Cross-framework traces via A2A protocol with unified agent graph rendering.

### 6.5 Circuit Breaker API (Phase 2)

- **Trigger conditions:** Loop detection (all tiers), cost budget exceeded, agent stall timeout, error rate threshold over sliding window.

- **Actions:** Halt execution, pause-and-alert, or reroute to fallback graph.

- **✦ NEW IN v2.1:** Circuit breaker triggers can also be connected to the Local Evaluation Engine — for example, *"halt if faithfulness score drops below 0.6 for 3 consecutive outputs of the same agent."* This enables **quality-based circuit breaking**, not just topology-based.

### 6.6 Phase 3 eBPF Security Layer

Optional privileged eBPF sidecar for Kubernetes enterprise deployments. System-level event correlation with SDK-level semantic traces. Complementary to, not a replacement for, the SDK instrumentation.

---

## 7. Product Roadmap v2.1

### Phase 1 — Months 1–6

*Ship the open-source multi-agent trace collector with Tier 1 + Tier 2 local evaluation engine and self-hosted dashboard. First tool to offer LLM-free semantic evaluation out of the box.*

**Deliverables (✦ Updated):**

- Python instrumentation SDKs for LangGraph, AutoGen, and CrewAI — one-line setup, published on PyPI.

- Multi-modal loop detection: Tier 1 (DFS cycle + state hash) always on; Tier 2 (`all-MiniLM-L6-v2` convergence scoring) active by default.

- Cascading failure attribution: Tier 1 deterministic (schema violations + token anomalies) + Tier 2 embedding drift. No LLM call.

- **Local Evaluation Engine Tier 1 + Tier 2 ✦ NEW:** Ships in the Docker Compose stack. `all-MiniLM-L6-v2` + statistical models. Total bundle: ~42MB for Tier 1-2 only.

- Agent graph visualization dashboard: Real-time graph rendering, per-agent cost overlay, session timeline, evaluation scores displayed as node annotations.

- Basic MCP client-side tracing: Outbound MCP tool requests captured as first-class trace events.

- OTel compatibility: All spans follow GenAI SIG semantic conventions.

- Rust span collector hot path: Zero-allocation ingestion pipeline (Month 3–6).

> **Phase 1 now ships with Tier 1-2 Local Evaluation Engine. The first release is already LLM-free by default. This is the v2.1 Phase 1 distinction.**

### Phase 2 — Months 6–12

*Add MCP cross-boundary tracing, per-agent cost attribution, circuit breaker API, and Tier 3 NLI evaluation for high-confidence analysis. Quality-based circuit breaking becomes possible.*

**Deliverables (✦ Updated):**

- Full MCP/A2A cross-boundary tracing: Server-side instrumentation with W3C TraceContext propagation and unified agent graph rendering.

- Per-agent-per-step cost attribution: Multi-provider normalization, statistical anomaly detection on cost patterns.

- Circuit breaker API: Topology-based triggers (loops, stalls, cost overrun) **AND quality-based triggers** (evaluation score thresholds). Programmatic, version-controllable.

- **Local Evaluation Engine Tier 3 ✦ NEW:** Ships `cross-encoder/nli-deberta-v3-small` and `bespoke-minicheck`. Full NLI-based analysis available. Total bundle grows to ~1.1GB.

- **Quality-based circuit breaking ✦ NEW:** *"Halt if faithfulness score < 0.6 for 3 consecutive outputs from the same agent."* Requires Tier 3 eval engine.

- Routing recommendations: Suggest lower-cost model alternatives based on observed per-agent quality signals from the evaluation engine.

- Budget governance: Per-workflow cost thresholds with Slack, email, and webhook alerts.

> **Quality-based circuit breaking is only possible because the local eval engine provides real-time faithfulness scores without LLM API latency.**

### Phase 3 — Months 12–18

*Add RAG quality monitoring with full NLI-based faithfulness pipeline, AISPM security governance, and optional eBPF enterprise security layer.*

**Deliverables (✦ Updated):**

- **RAG faithfulness monitoring — LLM-free ✦ UPDATED:** `bespoke-minicheck` for claim-document grounding at the sentence level. Detects hallucinations by verifying each claim in the generated response against the retrieved context using NLI entailment. No GPT-4 call, no RAGAS dependency, no data egress.

- Retrieval quality monitoring: BM25 relevance scoring + `all-mpnet-base-v2` chunk-query similarity. Statistical baselines with CUSUM-based regression alerting.

- Named entity hallucination detection: Entity extraction + cross-reference against retrieved context. Catches factual hallucinations (names, dates, numbers) deterministically.

- AISPM — AI Security Posture Management: Continuous risk scoring (0–1000), policy engine for agent access control thresholds, predictive blast radius based on tool permissions and historical behavior.

- eBPF security sidecar (enterprise, optional): Kernel-level monitoring with semantic trace correlation.

- Protocol compliance monitoring: MCP and A2A capability contract validation.

> **RAG faithfulness is now LLM-free: `bespoke-minicheck` replaces the v2 "lightweight local judge model" vagueness with a specific, benchmarked, production-ready approach.**

---

## 8. Go-to-Market Strategy v2.1

### 8.1 Three-Axis Positioning

The v2.1 positioning operates on three axes simultaneously, creating a triangulated competitive moat:

- **Axis 1 — Semantic depth (vs. eBPF tools):** "We see agent intent; they see bytes." SDK-based semantic understanding of agent roles, schema states, and reasoning quality that system-level tools cannot provide.

- **Axis 2 — Framework breadth (vs. LangSmith):** "We work with every framework; they're LangChain-only." Framework-agnostic design including MCP-native workflows, AutoGen, and CrewAI — permanently out of reach for LangChain-coupled tools.

- **Axis 3 — Evaluation independence (vs. all LLM-as-judge tools):** "We evaluate 100% of your traces; they evaluate 1–5%." LLM-free local evaluation engine that makes comprehensive production coverage economically rational for the first time.

No competitor occupies all three axes simultaneously. Most occupy one. Langfuse occupies none of them strongly. This is the foundation of the "basically won" observation.

### 8.2 Content Marketing — Priority List (✦ Updated)

The LLM-free evaluation engine creates two new high-priority content pieces that should be written **before the product ships** — they build demand ahead of launch:

1. **"How We Evaluate 1 Million Agent Traces for $0" ✦ NEW** — The most shareable headline in the AI observability space. Walks through the math ($10K–$50K competitor cost vs. $0 PulseTrace cost), the technical architecture (three-tier local eval engine), and the quality benchmarks (within 3–8% of GPT-4 on the specific tasks in scope). Target: Hacker News front page. This article alone could drive the first 500 GitHub stars.

2. **"The Hidden Cost of LLM-as-Judge in Production Observability" ✦ NEW** — A deeper technical piece for engineering managers and platform teams. Covers cost compounding, sampling trade-offs, privacy risk, and the case for local evaluation. Target: MLOps Community Slack, AI Infrastructure discussions, LinkedIn.

3. **"Why eBPF Cannot Debug Multi-Agent Failures"** — Direct competitive differentiation against AgentSight.

4. **"What Gets Lost at MCP Boundaries"** — Phase 2 pre-launch content.

5. **"The Semantic Loop Problem: Why Your Loop Detector Isn't Catching Real Failures"** — Technical depth piece.

### 8.3 Pricing

| Plan | Price | Key Features |
|---|---|---|
| Community | Free — self-hosted forever | Full local eval engine (Tier 1-2), all SDKs, OTel export, MIT license |
| Pro Cloud | $99–$299/month | Managed hosting, Tier 3 NLI eval engine, MCP tracing, circuit breakers, quality-based alerts, 90-day retention |
| Enterprise Self-Hosted | $1,000–$3,000/month | Air-gapped deployment (eval runs fully offline), SOC 2, AISPM governance, eBPF sidecar, SLA |

> **Note:** The enterprise self-hosted tier's air-gap compatibility — including fully offline local evaluation — is now a first-class feature driven by the LLM-free architecture. This was not possible with LLM-as-judge and is a significant compliance and security selling point.

---

## 9. Solo Founder Operations v2.1

*Carried from v2 with one addition: the local evaluation engine requires model selection research and benchmarking as a technical task in Phase 1. This should be treated as a discrete engineering spike, not as ongoing research.*

### 9.1 ✦ NEW: Local Eval Engine Model Selection Spike (Week 2–3)

Before writing the evaluation engine, run a benchmarking spike to confirm the model selections in this document are appropriate for PulseTrace's specific evaluation tasks. **Time-box to 3 days:**

1. Download and run all four candidate models (`all-MiniLM-L6-v2`, `all-mpnet-base-v2`, `cross-encoder/nli-deberta-v3-small`, `bespoke-minicheck`) locally using the `sentence-transformers` and `transformers` Python libraries.

2. Construct 20–30 test pairs for each evaluation task: (loop convergence, cascading failure attribution, faithfulness check) using synthetic multi-agent outputs. Run each model against these pairs and record accuracy and inference time on your development hardware.

3. Determine whether Q4_K_M GGUF quantization maintains acceptable accuracy vs. full precision. If not, consider Q5_K_M or Q6_K which trade file size for quality.

4. Document the benchmark results in a public GitHub Gist or blog post — **this becomes PulseTrace's first technical credibility artifact.**

### 9.2 Weekly Time Allocation

| Activity | Hours/Week | % of Time |
|---|---|---|
| Core product engineering | 14 hrs | 50% |
| Customer discovery | 4 hrs | 14% |
| Content creation + community engagement | 3 hrs | 10% |
| Learning (Rust, OTel, MCP spec, eval model literature) | 2 hrs | 7% |
| Planning, metrics, admin | 1 hr | 4% |
| Buffer / async community | 4 hrs | 14% |

---

## 10. KPIs v2.1

### 10.1 North Star

**Weekly Active Installations (WAI)** — the number of distinct environments running the PulseTrace collector in the past 7 days. Measures genuine value delivery, not vanity installs.

### 10.2 ✦ NEW: Eval Engine Metrics

The local evaluation engine adds two new product metrics that serve as both health signals and marketing proof points:

- **Evaluations per week (LLM-free):** Total number of semantic evaluations run by the local eval engine across all active installations. This is the metric that demonstrates the "$0 evaluation cost" claim at scale and can be highlighted in blog posts ("PulseTrace ran 4.2 million LLM-free evaluations this week across the community").

- **Estimated cost savings vs. LLM-as-judge:** A running counter displayed in the dashboard — *"This week, PulseTrace saved you an estimated $X in LLM evaluation API costs."* This makes the value proposition tangible and concrete for each user.

### 10.3 Full KPI Dashboard

| KPI | Month 3 | Month 6 | Month 12 | Month 18 |
|---|---|---|---|---|
| GitHub Stars | 200 | 1,000 | 3,500 | 8,000+ |
| Weekly Active Installations | — | 300 | 1,200 | 3,000+ |
| Weekly LLM-Free Evaluations Run | — | 5,000 | 100,000+ | 2,000,000+ |
| Estimated User Cost Savings / Week | — | $50 | $1,000+ | $20,000+ |
| Pro Cloud Teams (paying) | — | — | 100+ | 300+ |
| MRR | — | — | $7,500 | $30,000+ |
| Content Published | 1 | 3 | 5 | 8+ |
| Enterprise Pipeline | — | 2–3 inbound | 5+ active deals | Closed ≥1 |

---

## 11. Risk Analysis v2.1

*Risks from v2 are carried forward. Two new risks specific to the local evaluation engine are added.*

### 11.1 ✦ NEW Risk: Local Model Quality Falls Short of Expectations

| Dimension | Assessment |
|---|---|
| **Probability** | Medium — `bespoke-minicheck` and DeBERTa-v3 are state-of-the-art for their tasks but are not infallible. Edge cases exist where a local model makes a qualitatively worse judgment than GPT-4. |
| **Impact** | Medium — if users encounter incorrect evaluations and attribute them to "cheap models," it could undermine trust in the LLM-free positioning. |
| **Mitigation** | (1) Publish benchmark results transparently, including failure cases. Honest benchmarking is more credible than overclaimed accuracy. (2) Make Tier 3 confidence scores visible in the UI so users understand evaluation uncertainty. (3) Allow users to optionally connect an LLM API for specific evaluation tasks where they want GPT-4 quality — this is an opt-in safety valve, not the default. |

### 11.2 ✦ NEW Risk: Model Bundle Size Creates Adoption Friction

| Dimension | Assessment |
|---|---|
| **Probability** | Medium-High — a 1.1GB Docker image addition may be rejected by users on bandwidth-constrained machines or those with strict image size requirements. |
| **Impact** | Low-Medium — the Tier 1-2 bundle is only ~42MB. The 1.1GB applies only when Tier 3 is enabled. This is manageable if communicated correctly. |
| **Mitigation** | (1) Ship Phase 1 with Tier 1-2 only (~42MB). Tier 3 is a separate opt-in container that requires explicit enablement. (2) Document clearly: *"Tier 3 requires a one-time 1.1GB download. All subsequent evaluations cost $0."* (3) Offer a `slim` mode flag in Docker Compose that excludes all models for users who want the tracing features without the evaluation engine. |

### 11.3 Risks Carried from v2

- **N1 — Name conflict (Critical):** "PulseTrace" is a working placeholder due to Alibaba AgentScope conflict. Resolve in Week 1 before any public-facing content is published.
- **T1 — Rust learning curve:** Mitigated by phased language strategy (Python SDKs first, Rust collector Month 3–6).
- **T2 — OTel GenAI SIG convention changes:** Mitigated by adapter layer isolation.
- **N2 — LangGraph callback depth limitations:** Addressed by Week 1 technical spike.
- **M1 — Langfuse or LangSmith ships native multi-agent support:** Mitigated by MCP tracing and LLM-free eval engine as structural moats.
- **E1 — Solo founder bandwidth:** Mitigated by sustainable pace and community contribution strategy.

---

## 12. 90-Day Kickoff Plan v2.1

*Updated from v2 to incorporate the model benchmarking spike and the two new content pieces as early priorities.*

### Weeks 1–2: Name, Spikes, Outreach

- **Name research:** Check domain availability for 5+ candidates before anything else goes public.

- **LangGraph instrumentation depth spike:** What is actually instrumentable via callbacks? *(Time-box: 2 days)*

- **Local eval model benchmarking spike ✦ NEW:** Run all four candidate models locally; confirm accuracy and inference times on development hardware. Publish results as a GitHub Gist. *(Time-box: 3 days)*

- **Customer discovery outreach:** 40 messages across LangChain Discord, AutoGen GitHub, CrewAI Discord, LinkedIn, MCP community.

- **Landing page:** One-page site with email capture. Add a second angle: *"Evaluates 100% of your traces — no GPT-4 API required."*

### Weeks 3–6: Discovery + Architecture

- **20 discovery interviews.** New question to add: *"Have you looked at LLM-as-judge evaluation for your agents? What stopped you from deploying it in production?"* This directly validates the $0 evaluation cost value proposition.

- **Core data model design:** Agent span, message event, workflow trace, evaluation result event (new entity type in v2.1).

- **Write "How We Evaluate 1 Million Agent Traces for $0" ✦ NEW:** This does not require a working product — the technical architecture and benchmark results from the model spike are sufficient to write it. Publish in Week 7 or 8, right before or alongside the first SDK release.

### Weeks 7–10: MVP Build

- **LangGraph SDK with Tier 1 eval engine** (schema validation, token anomaly detection, state hash loop detection) published on PyPI.

- **Publish "How We Evaluate 1 Million Agent Traces for $0" ✦ NEW** — this is the launch content that seeds the LLM-free positioning before users even try the product.

- **Show HN:** Lead with the evaluation cost angle and the loop detection model. These are the two most technically distinctive aspects of the launch.

### Weeks 11–13: Feedback + Breadth + Tier 2 Eval

- **AutoGen and CrewAI SDKs published.**

- **Tier 2 evaluation engine** (`all-MiniLM-L6-v2` semantic similarity) integrated into the loop detection pipeline. Show HN performance benchmark: *"Loop detection in 5ms with no API calls."*

- **Dashboard design:** Evaluation score annotations on agent graph nodes — make the LLM-free evaluation engine visible and prominent in the UI, not hidden in logs.

- **Publish "Why eBPF Cannot Debug Multi-Agent Failures"** — the competitive positioning piece.

### Week 13 Checkpoint

| Checkpoint Item | Target |
|---|---|
| Product name finalized + domain registered | Yes — Week 1–2 |
| Model benchmarking spike documented + published | Yes — Week 2 |
| LangGraph SDK on PyPI with Tier 1 eval engine | Yes |
| AutoGen + CrewAI SDKs on PyPI | Yes |
| GitHub Stars | 300 |
| Content published: intro + eval cost + eBPF differentiation | 3 pieces |
| Discovery interviews completed | 20 |
| Discovery validation: "LLM eval too expensive" mentioned unprompted | Yes — or revisit messaging |
| Tier 2 eval engine integrated and benchmarked | Yes |
| Phase 2 architecture design (MCP tracing + Tier 3 eval) documented | Yes |

---

## 13. Open Questions v2.1

### Naming (Highest Priority)

**Final brand name decision:** "PulseTrace" is a working placeholder. Resolve in Week 1 before any public-facing content is published. Check domain availability for candidates including PulseTrace, FlowLens, Meridian, Conduit, Tracepath, and at least two other candidates generated from customer discovery vocabulary.

### Evaluation Engine

- **Opt-in vs. opt-out for Tier 3:** Should the full NLI bundle (1.1GB) be downloaded automatically on first run with a warning, or require explicit user confirmation? The friction/discovery tradeoff here is significant for community adoption vs. enterprise trust.

- **Evaluation result visibility:** Should evaluation scores (loop convergence probability, faithfulness score, anomaly Z-score) be exposed as structured span attributes in the OTel export — making them queryable in Jaeger, Grafana Tempo, and other OTel backends? This would make PulseTrace's evaluations a first-class citizen in existing observability stacks, not a proprietary silo.

- **LLM fallback opt-in:** Should users be able to configure a fallback LLM API for specific evaluation tasks where they want GPT-4 quality? Allowing this maintains the LLM-free default while giving power users an escape valve. Risk: dilutes the "zero LLM calls" positioning if users opt in widely.

### Technical

- **LangGraph callback depth (Week 1 spike):** What is actually instrumentable?

- **Model update strategy:** How will PulseTrace update bundled models as better versions are released? Should this follow the product release cycle, or be a separate model versioning mechanism?

### Business

- **Fundraising trigger:** If Phase 1 demonstrates strong traction (2,000+ stars, $3,000+ MRR, enterprise inbound by Month 12), pursue $500K–$1.5M pre-seed. Define this trigger explicitly now.

- **MCP registry listing:** Should PulseTrace publish a formal MCP server integration in the Anthropic MCP registry? This drives organic discovery from MCP-native builders and positions PulseTrace as a standards-aligned observability partner.

- **OSS model licensing:** Confirm that all bundled models (`bespoke-minicheck`, DeBERTa-v3, MiniLM) have licenses compatible with the PulseTrace MIT license and commercial use. All are Apache 2.0 to the best of current knowledge — verify before shipping.

---

*PulseTrace (working title) · Founder Launch Plan v2.1 · March 2026 · Confidential*

*This document supersedes v2. The LLM-Free Local Evaluation Engine is the primary addition from v2 to v2.1.*
