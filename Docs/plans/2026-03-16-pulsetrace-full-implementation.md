# PulseTrace — Full Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build PulseTrace, a self-hosted open-source Multi-Agent Observability Platform with cost-efficient hybrid evaluation, from zero code to production-ready over 16 months across three phases.

**Architecture:** 8 services — Python SDKs → Go Span Collector → Redis Streams → Agent Graph Analyzer + Hybrid Eval Engine → TimescaleDB → FastAPI Server → React Dashboard. Phase 2 adds Circuit Breaker API and Tier 4 LLM fallback. Phase 3 adds ClickHouse migration, eBPF sidecar, and optional Rust hot-path.

**Tech Stack:** Python 3.11+ / Pydantic v2 / sentence-transformers / FastAPI · Go 1.22+ / goroutines / protobuf · React + TypeScript / Vite / react-flow / recharts / tailwindcss · TimescaleDB (PostgreSQL 16) · Redis 7 · Docker Compose · OTel OTLP

---

## Critical Reading Before Starting

- **ARCHITECTURE.md** — canonical specification for all component interfaces, data models, SQL DDL, API surface, and environment variables. This plan derives from it. When in doubt, ARCHITECTURE.md wins.
- **TODO.md** — exhaustive task tracker aligned to this plan. Use it to track completion status.
- **Naming:** "PulseTrace" is a brand placeholder (Alibaba conflict). User handles brand resolution (TODO §0.1). All code uses `pulsetrace` as the package/namespace until the brand is finalized — expect a rename sweep before launch.
- **Dependency graph:** strictly follow the order in TODO.md §Dependency Graph. `pulsetrace-core` SpanEmitter interface must be stable before any framework SDK is published.

---

## File Structure

This is the canonical layout. Every path mentioned in tasks below maps to this structure.

```
/
├── sdks/
│   ├── pulsetrace-core/
│   │   ├── pyproject.toml
│   │   ├── src/pulsetrace_core/
│   │   │   ├── __init__.py
│   │   │   ├── models.py          # Pydantic v2 data models (canonical schema)
│   │   │   ├── plugin.py          # SpanEmitter Protocol (semver-stable)
│   │   │   ├── tracer.py          # Tracer context manager
│   │   │   ├── exporter.py        # OTel OTLP exporter (gRPC + HTTP)
│   │   │   └── context.py         # W3C TraceContext propagation
│   │   └── tests/
│   │       ├── test_models.py
│   │       ├── test_tracer.py
│   │       ├── test_exporter.py
│   │       ├── test_queue.py          # async span queue tests
│   │       └── test_plugin.py
│   ├── pulsetrace-langgraph/
│   │   ├── pyproject.toml
│   │   ├── src/pulsetrace_langgraph/
│   │   │   ├── __init__.py
│   │   │   └── hooks.py           # SpanEmitter impl for LangGraph
│   │   └── tests/
│   ├── pulsetrace-autogen/
│   │   ├── pyproject.toml
│   │   ├── src/pulsetrace_autogen/
│   │   │   ├── __init__.py
│   │   │   └── hooks.py
│   │   └── tests/
│   ├── pulsetrace-crewai/
│   │   ├── pyproject.toml
│   │   ├── src/pulsetrace_crewai/
│   │   │   ├── __init__.py
│   │   │   └── hooks.py
│   │   └── tests/
│   └── pulsetrace-openai-agents/
│       ├── pyproject.toml
│       ├── src/pulsetrace_openai_agents/
│       │   ├── __init__.py
│       │   └── hooks.py
│       └── tests/
├── collector/
│   ├── placeholder/               # Python OTLP receiver (Phase 1, Month 1–3)
│   │   ├── main.py
│   │   ├── receiver.py
│   │   ├── publisher.py
│   │   ├── Dockerfile
│   │   └── tests/
│   └── go/                        # Go collector (Phase 1, Month 3–5)
│       ├── go.mod
│       ├── go.sum
│       ├── main.go
│       ├── internal/
│       │   ├── receiver/
│       │   │   ├── grpc.go        # OTLP gRPC receiver
│       │   │   └── http.go        # OTLP HTTP/JSON receiver
│       │   ├── processor/
│       │   │   ├── pool.go        # sync.Pool span allocation
│       │   │   └── batch.go       # batching window logic
│       │   └── publisher/
│       │       └── redis.go       # Redis Stream publisher
│       ├── pkg/
│       │   └── plugin/
│       │       └── processor.go   # SpanProcessor interface
│       ├── Dockerfile
│       └── tests/
├── analyzer/
│   ├── main.py                    # Redis Stream consumer + service entrypoint
│   ├── graph.py                   # In-memory AgentGraph builder
│   ├── algorithms/
│   │   ├── dfs.py                 # DFS cycle detection
│   │   ├── sha256.py              # SHA-256 state hash / stall detection
│   │   ├── bfs.py                 # BFS cascading failure attribution
│   │   └── fsm.py                 # Session state machine
│   ├── storage.py                 # TimescaleDB writer
│   ├── Dockerfile
│   └── tests/
│       ├── test_dfs.py
│       ├── test_sha256.py
│       ├── test_bfs.py
│       └── test_fsm.py
├── eval/
│   ├── main.py                    # Redis Stream consumer + service entrypoint
│   ├── pipeline.py                # Tier orchestration (1 → 2 → 3 → 4)
│   ├── tier1/
│   │   ├── schema_validator.py    # Pydantic output validation
│   │   ├── token_stats.py         # Z-score + CUSUM per agent
│   │   ├── sha256_stall.py        # State hash stall detector (shared w/ analyzer)
│   │   └── isolation_forest.py    # scikit-learn IsolationForest
│   ├── tier2/
│   │   ├── model_loader.py        # Warm model loader (MiniLM + mpnet)
│   │   ├── loop_convergence.py    # Cosine similarity loop detector
│   │   └── drift.py               # Session-level embedding drift
│   ├── tier3/                     # Phase 2 — shipped in separate container
│   │   ├── model_loader.py
│   │   ├── entailment.py          # DeBERTa-v3-base NLI
│   │   └── faithfulness.py        # MiniCheck-Flan-T5-Large
│   ├── tier4/                     # Phase 1 scaffolding, Phase 2 full release
│   │   └── llm_fallback.py        # OpenAI / Anthropic dispatcher
│   ├── Dockerfile
│   └── tests/
│       ├── test_tier1.py
│       ├── test_tier2.py
│       └── fixtures/              # Synthetic span fixtures
├── api/
│   ├── main.py                    # FastAPI app factory
│   ├── routers/
│   │   ├── health.py
│   │   ├── traces.py
│   │   ├── sessions.py
│   │   ├── agents.py
│   │   ├── evaluations.py
│   │   ├── alerts.py
│   │   └── circuit_breakers.py    # Phase 2
│   ├── websockets/
│   │   └── handlers.py            # WS bridges for 4 streams
│   ├── db.py                      # Async SQLAlchemy connection pool
│   ├── redis_client.py            # Redis async client wrapper
│   ├── middleware.py              # API key auth + request logging
│   ├── Dockerfile
│   └── tests/
│       ├── test_traces.py
│       ├── test_sessions.py
│       ├── test_websockets.py
│       ├── test_db.py                 # DB connectivity integration tests
│       └── conftest.py
├── dashboard/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tailwind.config.ts
│   ├── src/
│   │   ├── main.tsx
│   │   ├── App.tsx
│   │   ├── api/
│   │   │   ├── client.ts          # Typed REST client
│   │   │   └── websocket.ts       # WS client w/ reconnect
│   │   ├── views/
│   │   │   ├── AgentGraph.tsx     # react-flow force-directed graph
│   │   │   ├── TraceTimeline.tsx  # Gantt-style span timeline
│   │   │   ├── FailureAnalysis.tsx
│   │   │   ├── LoopAlerts.tsx
│   │   │   ├── CostAttribution.tsx
│   │   │   └── SessionAnalytics.tsx
│   │   ├── components/
│   │   │   ├── SpanCard.tsx
│   │   │   ├── AlertBadge.tsx
│   │   │   └── CostWidget.tsx
│   │   ├── store/
│   │   │   └── index.ts           # Zustand global state
│   │   └── plugins/
│   │       └── registry.ts        # Component Registry + slot system
│   ├── Dockerfile                 # nginx serve static build
│   └── tests/                     # Vitest component tests
├── infra/
│   ├── docker-compose.yml
│   ├── docker-compose.override.yml
│   ├── .env.example
│   ├── Makefile
│   └── db/
│       └── migrations/
│           ├── 001_initial.sql    # All tables, hypertables, indexes
│           ├── 002_circuit_breakers.sql  # Phase 2
│           └── 003_tier4_support.sql    # Before Task 2.6 — tier_used CHECK allows 4
├── Docs/
│   ├── spikes/
│   │   ├── langgraph-callback-depth.md
│   │   ├── otel-attribute-mapping.md
│   │   └── eval-model-benchmarks.md
│   ├── load-testing/
│   ├── plugin-interface.md
│   └── plans/
│       └── (this file)
├── ARCHITECTURE.md
├── TODO.md
├── CONTRIBUTING.md
├── LICENSE
└── README.md
```

---

## Chunk 1: Phase 0 — Foundation

> All Phase 0 tasks block everything else. Complete before writing any service code.

---

### Task 0.2: Development Environment Setup

**Files:**
- Create: `CONTRIBUTING.md`
- Create: `LICENSE`
- Create: `README.md`
- Create: `.github/workflows/ci.yml`
- Create: `.pre-commit-config.yaml`
- Create: `.gitignore`

- [ ] **Step 1: Verify toolchain versions**

```bash
python --version   # expect 3.11+
go version         # expect go1.22+
node --version     # expect v20+
docker --version   # expect 24+
docker compose version  # expect 2.x
redis-server --version  # expect 7.x
psql --version     # expect 16 (via TimescaleDB)
```

- [ ] **Step 2: Create project directory skeleton**

```bash
mkdir -p sdks/pulsetrace-core/src/pulsetrace_core
mkdir -p sdks/pulsetrace-langgraph/src/pulsetrace_langgraph
mkdir -p sdks/pulsetrace-autogen/src/pulsetrace_autogen
mkdir -p sdks/pulsetrace-crewai/src/pulsetrace_crewai
mkdir -p sdks/pulsetrace-openai-agents/src/pulsetrace_openai_agents
mkdir -p collector/placeholder collector/go
mkdir -p analyzer/algorithms analyzer/tests
mkdir -p eval/tier1 eval/tier2 eval/tier3 eval/tier4 eval/tests/fixtures
mkdir -p api/routers api/websockets api/tests
mkdir -p dashboard/src/views dashboard/src/api dashboard/src/components dashboard/src/store dashboard/src/plugins
mkdir -p infra/db/migrations
mkdir -p Docs/spikes Docs/load-testing Docs/plans
```

- [ ] **Step 3: Write `.pre-commit-config.yaml`**

```yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.4.0
    hooks:
      - id: ruff
        args: [--fix]
      - id: ruff-format
  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v1.9.0
    hooks:
      - id: mypy
        additional_dependencies: [pydantic>=2.0, types-redis]
  - repo: local
    hooks:
      - id: golangci-lint
        name: golangci-lint
        entry: golangci-lint run ./...
        language: system
        files: \.go$
        pass_filenames: false
```

- [ ] **Step 4: Run pre-commit install**

```bash
pip install pre-commit
pre-commit install
```

Expected: `pre-commit installed at .git/hooks/pre-commit`

- [ ] **Step 5: Write `.github/workflows/ci.yml`**

```yaml
name: CI
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  python-lint-test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - run: pip install pre-commit
      - run: pre-commit run --all-files

  go-lint-test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-go@v5
        with:
          go-version: "1.22"
      - run: cd collector/go && go test ./...
```

- [ ] **Step 6: Write `LICENSE` (MIT)**

```
MIT License

Copyright (c) 2026 PulseTrace Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
```

- [ ] **Step 7: Write initial `README.md`**

```markdown
# PulseTrace — Multi-Agent Observability Platform

> ⚠️ Coming soon. Star to follow progress.

Self-hosted, open-source observability for production multi-agent AI systems.
Detects loops, cascading failures, cost overruns, and quality regressions —
without sending your data to an LLM.

## Quick Start (coming soon)

\`\`\`bash
git clone https://github.com/<org>/pulsetrace
docker compose up
\`\`\`

## Star us on GitHub to stay updated.
```

- [ ] **Step 8: Write initial `CONTRIBUTING.md`** with dev setup instructions (Python 3.11+, Go 1.22+, Node 20+, Docker Desktop, pre-commit).

- [ ] **Step 9: Commit**

```bash
git add .
git commit -m "chore: initialize project scaffold with CI and pre-commit"
```

---

### Task 0.3: Technical Spike — LangGraph Callback Depth

> Time-box: 2 days. Answers: which LangGraph events are observable via hooks? Can W3C traceparent propagate through LangGraph state? Result drives hook design in Task 1.2.

**Files:**
- Create: `Docs/spikes/langgraph-callback-depth.md`

- [ ] **Step 1: Create throwaway spike environment**

```bash
python -m venv /tmp/langgraph-spike && source /tmp/langgraph-spike/bin/activate
pip install langgraph langchain-openai
```

- [ ] **Step 2: Write a 3-node LangGraph workflow and instrument every available callback**

Create `/tmp/spike_langgraph.py`:

```python
from langgraph.graph import StateGraph, END
from langchain_core.callbacks import BaseCallbackHandler
from typing import TypedDict, Any

class State(TypedDict):
    messages: list[str]

class InspectorCallback(BaseCallbackHandler):
    def on_chain_start(self, serialized, inputs, **kwargs):
        print(f"[chain_start] {serialized.get('name')} inputs={list(inputs.keys())}")

    def on_chain_end(self, outputs, **kwargs):
        print(f"[chain_end] outputs={list(outputs.keys())}")

    def on_llm_start(self, serialized, prompts, **kwargs):
        print(f"[llm_start] model={serialized.get('name')}")

    def on_llm_end(self, response, **kwargs):
        print(f"[llm_end] usage={response.llm_output}")

    def on_tool_start(self, serialized, input_str, **kwargs):
        print(f"[tool_start] {serialized.get('name')}")

    def on_tool_end(self, output, **kwargs):
        print(f"[tool_end] output={str(output)[:50]}")

def planner(state: State) -> State:
    return {"messages": state["messages"] + ["planned"]}

def executor(state: State) -> State:
    return {"messages": state["messages"] + ["executed"]}

def critic(state: State) -> State:
    return {"messages": state["messages"] + ["reviewed"]}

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
result = app.invoke({"messages": []}, config={"callbacks": [cb]})
print("Final state:", result)
```

```bash
python /tmp/spike_langgraph.py
```

- [ ] **Step 3: Test traceparent propagation through LangGraph state**

Verify whether `state["traceparent"]` can carry W3C trace context across nodes. Document: yes/no, and how.

- [ ] **Step 4: Test async graph** (`AsyncStateGraph`) — verify callback parity.

- [ ] **Step 5: Document findings in `Docs/spikes/langgraph-callback-depth.md`**

The document must answer:
1. Which events are observable (node start/end, state transitions, handoffs, tool calls)?
2. Which events are NOT observable without graph modification?
3. Async vs. sync callback behavior — any parity gap?
4. Streaming token callback availability?
5. Can `traceparent` propagate through LangGraph state? How?

- [ ] **Step 6: Commit**

```bash
git add Docs/spikes/langgraph-callback-depth.md
git commit -m "docs: LangGraph callback depth spike results"
```

---

### Task 0.4: Technical Spike — OTel GenAI SIG Attribute Schema

> Time-box: 1 day. Maps PulseTrace Span fields to OTel GenAI SIG names. Identifies custom `pt.*` attributes needed.

**Files:**
- Create: `Docs/spikes/otel-attribute-mapping.md`

- [ ] **Step 1: Read current OTel GenAI SIG conventions**

Visit `https://opentelemetry.io/docs/specs/semconv/gen-ai/` and `https://github.com/open-telemetry/semantic-conventions`.

- [ ] **Step 2: Map each PulseTrace `Span` field to OTel attribute**

Document a mapping table like:

| PulseTrace Field | OTel GenAI SIG Attribute | Notes |
|---|---|---|
| `model` | `gen_ai.request.model` | Standard |
| `input_tokens` | `gen_ai.usage.input_tokens` | Standard |
| `output_tokens` | `gen_ai.usage.output_tokens` | Standard |
| `agent_id` | `pt.agent.id` | Custom namespace |
| `framework` | `pt.agent.framework` | Custom namespace |
| `session_id` | `pt.session.id` | Custom namespace |
| `cost_usd` | `pt.cost.usd` | Custom namespace |
| `agent_role` | `pt.agent.role` | Custom namespace |

- [ ] **Step 3: Identify custom `pt.*` attributes** — list all attributes needing the `pt.*` namespace because OTel GenAI SIG has no equivalent.

- [ ] **Step 4: Design adapter layer spec** — document how `otel_attributes: dict` in `Span` model will store the raw OTel attributes, and how the adapter translates on write.

- [ ] **Step 5: Subscribe** to `opentelemetry/semantic-conventions` GitHub releases for change notifications.

- [ ] **Step 6: Write `Docs/spikes/otel-attribute-mapping.md`** with full mapping table and adapter design.

- [ ] **Step 7: Commit**

```bash
git add Docs/spikes/otel-attribute-mapping.md
git commit -m "docs: OTel GenAI SIG attribute mapping spike"
```

---

### Task 0.5: Technical Spike — Local Eval Model Benchmarking

> Time-box: 3 days. Validates all 4 bundled models for accuracy + latency. Produces first public credibility artifact (GitHub Gist). Resolves Open Questions E-1, E-2, B-3.

**Files:**
- Create: `Docs/spikes/eval-model-benchmarks.md`
- Create: `Docs/spikes/benchmarks/` (test pair datasets)

- [ ] **Step 1: Set up benchmark environment**

```bash
python -m venv /tmp/eval-spike && source /tmp/eval-spike/bin/activate
pip install sentence-transformers transformers scikit-learn torch
```

- [ ] **Step 2: Verify licenses for all 4 models before downloading**

```
all-MiniLM-L6-v2     — confirm Apache 2.0 on HuggingFace
all-mpnet-base-v2    — confirm Apache 2.0 on HuggingFace
DeBERTa-v3-base      — confirm Apache 2.0 on HuggingFace
MiniCheck-Flan-T5-Large — confirm Apache 2.0 on HuggingFace
```

⚠️ **BLOCKER:** If ANY model is not Apache 2.0 compatible, stop and escalate to user before proceeding. Do not ship models with incompatible licenses.

- [ ] **Step 3: Create 25 test pairs per task**

Write `/tmp/benchmark_data.py` to generate:
- **Loop convergence** (25 pairs): semantically similar but non-identical agent outputs → label: convergent / not-convergent
- **Cascading failure** (25 pairs): expected output vs. degraded output across agent chain → label: pass / fail
- **Faithfulness** (25 pairs): claim-document grounding, synthetic RAG examples → label: supported / unsupported

- [ ] **Step 4: Benchmark `all-MiniLM-L6-v2`**

```python
from sentence_transformers import SentenceTransformer
import time, numpy as np

model = SentenceTransformer("all-MiniLM-L6-v2")
# Warm up
model.encode(["warmup"])

latencies = []
correct = 0
for pair in loop_convergence_pairs:
    t0 = time.perf_counter()
    emb = model.encode([pair["a"], pair["b"]])
    sim = np.dot(emb[0], emb[1]) / (np.linalg.norm(emb[0]) * np.linalg.norm(emb[1]))
    latencies.append((time.perf_counter() - t0) * 1000)
    pred = "convergent" if sim > 0.95 else "not-convergent"
    correct += int(pred == pair["label"])

print(f"Accuracy: {correct/25:.2%}")
print(f"P50 latency: {np.percentile(latencies,50):.1f}ms")
print(f"P99 latency: {np.percentile(latencies,99):.1f}ms")
print(f"Model size: 22MB")
```

- [ ] **Step 5: Benchmark `all-mpnet-base-v2`** — same pattern, expect ~15ms P99.

- [ ] **Step 6: Benchmark `DeBERTa-v3-base`** — NLI entailment. Expect 20–40ms P99 on CPU.

```python
from transformers import pipeline
nli = pipeline("text-classification", model="microsoft/deberta-v3-base",
               device=-1)  # CPU
# Test: "does output follow from context?"
```

- [ ] **Step 7: Benchmark `MiniCheck-Flan-T5-Large`** — faithfulness. Expect ~80ms/claim on CPU.

- [ ] **Step 8: Test Q4_K_M GGUF quantization** — measure accuracy delta vs. full precision. If delta >3%, test Q5_K_M.

- [ ] **Step 9: Confirm `bespoke-minicheck-7B` requires GPU** — document as optional upgrade only, not in default bundle.

- [ ] **Step 10: Write `Docs/spikes/eval-model-benchmarks.md`** with full accuracy/latency tables, quantization conclusions, and license verification status.

- [ ] **Step 11: Publish results as public GitHub Gist** — this is the first technical credibility artifact. Title: "Local LLM Evaluation Model Benchmarks for Multi-Agent Observability".

- [ ] **Step 12: Commit**

```bash
git add Docs/spikes/eval-model-benchmarks.md
git commit -m "docs: eval model benchmark results — first public credibility artifact"
```

---

### Task 0.6: Core Data Model Design

> Finalizes all Pydantic v2 models, TimescaleDB DDL, and Redis key schema before any service code is written. Everything downstream depends on this.

**Files:**
- Create: `sdks/pulsetrace-core/src/pulsetrace_core/models.py`
- Create: `sdks/pulsetrace-core/tests/test_models.py`
- Create: `infra/db/migrations/001_initial.sql`

- [ ] **Step 1: Write the failing model tests**

Create `sdks/pulsetrace-core/tests/test_models.py`:

```python
import pytest
from uuid import uuid4
from datetime import datetime, timezone
from pulsetrace_core.models import (
    Span, AgentEvent, WorkflowTrace, EvaluationResult,
    AgentNode, AgentEdge, AgentGraph, CircuitBreakerRule
)

def now() -> datetime:
    return datetime.now(tz=timezone.utc)

class TestSpan:
    def test_minimal_valid_span(self):
        span = Span(
            span_id=uuid4(),
            trace_id=uuid4(),
            session_id=uuid4(),
            agent_id="agent-1",
            agent_name="PlannerAgent",
            framework="langgraph",
            operation_type="llm_call",
            start_time=now(),
        )
        assert span.status == "ok"
        assert span.input_payload is None
        assert span.otel_attributes == {}

    def test_invalid_framework_rejected(self):
        with pytest.raises(Exception):
            Span(
                span_id=uuid4(), trace_id=uuid4(), session_id=uuid4(),
                agent_id="a", agent_name="A", framework="invalid_framework",
                operation_type="llm_call", start_time=now()
            )

    def test_invalid_operation_type_rejected(self):
        with pytest.raises(Exception):
            Span(
                span_id=uuid4(), trace_id=uuid4(), session_id=uuid4(),
                agent_id="a", agent_name="A", framework="langgraph",
                operation_type="unknown_op", start_time=now()
            )

    def test_serialization_roundtrip(self):
        span = Span(
            span_id=uuid4(), trace_id=uuid4(), session_id=uuid4(),
            agent_id="a", agent_name="A", framework="crewai",
            operation_type="tool_call", start_time=now(),
            input_tokens=100, output_tokens=50, cost_usd=0.003
        )
        data = span.model_dump()
        restored = Span.model_validate(data)
        assert restored.span_id == span.span_id
        assert restored.cost_usd == span.cost_usd


class TestEvaluationResult:
    def test_tier_used_must_be_1_2_or_3(self):
        with pytest.raises(Exception):
            EvaluationResult(
                result_id=uuid4(), span_id=uuid4(), trace_id=uuid4(),
                evaluation_type="loop_topological",
                tier_used=5,  # invalid
                score=0.8, confidence=0.9, verdict="pass",
                timestamp=now()
            )

    def test_llm_call_made_defaults_false(self):
        result = EvaluationResult(
            result_id=uuid4(), span_id=uuid4(), trace_id=uuid4(),
            evaluation_type="cost_anomaly",
            tier_used=1, score=0.0, confidence=1.0, verdict="warn",
            timestamp=now()
        )
        assert result.llm_call_made is False

    def test_score_must_be_between_0_and_1(self):
        with pytest.raises(Exception):
            EvaluationResult(
                result_id=uuid4(), span_id=uuid4(), trace_id=uuid4(),
                evaluation_type="loop_topological",
                tier_used=1, score=1.5,  # invalid
                confidence=0.9, verdict="pass", timestamp=now()
            )


class TestAgentGraph:
    def test_cycle_detection_fields(self):
        graph = AgentGraph(
            graph_id=uuid4(), session_id=uuid4(), trace_id=uuid4(),
            has_cycle=True,
            cycle_paths=[["agent-a", "agent-b", "agent-a"]],
            last_updated=now()
        )
        assert graph.has_cycle is True
        assert len(graph.cycle_paths) == 1
```

- [ ] **Step 2: Run tests — expect FAIL (models not implemented yet)**

```bash
cd sdks/pulsetrace-core && pip install -e ".[dev]" && pytest tests/test_models.py -v
```

Expected: `ModuleNotFoundError: No module named 'pulsetrace_core'`

- [ ] **Step 3: Create `pyproject.toml` for pulsetrace-core**

Create `sdks/pulsetrace-core/pyproject.toml`:

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "pulsetrace-core"
version = "0.1.0"
description = "PulseTrace core SDK — base tracer and data models"
readme = "README.md"
requires-python = ">=3.11"
license = {text = "MIT"}
dependencies = [
    "pydantic>=2.0",
    "opentelemetry-sdk>=1.24",
    "opentelemetry-exporter-otlp-proto-grpc>=1.24",
    "opentelemetry-exporter-otlp-proto-http>=1.24",
]

[project.optional-dependencies]
dev = ["pytest>=8.0", "pytest-asyncio>=0.23"]

[tool.hatch.build.targets.wheel]
packages = ["src/pulsetrace_core"]
```

- [ ] **Step 4: Implement `models.py`** — copy the exact Pydantic v2 models from `ARCHITECTURE.md §4`. Do not deviate; these are the canonical definitions.

```python
# sdks/pulsetrace-core/src/pulsetrace_core/models.py
from __future__ import annotations
from datetime import datetime
from typing import Literal, Optional
from uuid import UUID
from pydantic import BaseModel, Field

# --- paste exact models from ARCHITECTURE.md §4 here ---
# Span, AgentEvent, WorkflowTrace, EvaluationResult,
# AgentNode, AgentEdge, AgentGraph, CircuitBreakerRule
```

Key constraints to verify:
- `EvaluationResult.tier_used: Literal[1, 2, 3]` — Tier 4 is opt-in and tracked separately
- `EvaluationResult.llm_call_made: bool = False` — non-nullable, audit field
- `Span.framework` and `Span.operation_type` — validate as Literals

- [ ] **Step 5: Create `sdks/pulsetrace-core/src/pulsetrace_core/__init__.py`**

```python
from .models import (
    Span, AgentEvent, WorkflowTrace, EvaluationResult,
    AgentNode, AgentEdge, AgentGraph, CircuitBreakerRule
)

__all__ = [
    "Span", "AgentEvent", "WorkflowTrace", "EvaluationResult",
    "AgentNode", "AgentEdge", "AgentGraph", "CircuitBreakerRule",
]
```

- [ ] **Step 6: Run tests — expect PASS**

```bash
cd sdks/pulsetrace-core && pytest tests/test_models.py -v
```

Expected: All tests pass.

- [ ] **Step 7: Write `infra/db/migrations/001_initial.sql`** — copy exact DDL from `ARCHITECTURE.md §5.1`.

This file must include exactly:
1. `CREATE TABLE spans` + `create_hypertable` + 4 indexes
2. `CREATE TABLE agent_events` + `create_hypertable` + 2 indexes
3. `CREATE TABLE workflow_traces` + `create_hypertable` + 2 indexes
4. `CREATE TABLE evaluation_results` + `create_hypertable` + 2 indexes
5. `CREATE TABLE agent_graphs` + 3 indexes
6. `CREATE TABLE circuit_breaker_rules` (Phase 2 — include now to avoid schema breaks)
7. `CREATE TABLE circuit_breaker_events` + `create_hypertable` (Phase 2)
8. Retention policies: `SELECT add_retention_policy('spans', INTERVAL '30 days');` etc.

- [ ] **Step 8: Validate SQL against local TimescaleDB**

```bash
docker run --rm -e POSTGRES_PASSWORD=pulse -e POSTGRES_USER=pulse \
  -e POSTGRES_DB=pulsetrace -p 5432:5432 \
  -d timescale/timescaledb:latest-pg16
sleep 3
psql postgresql://pulse:pulse@localhost:5432/pulsetrace -f infra/db/migrations/001_initial.sql
```

Expected: All statements run without error.

- [ ] **Step 9: Commit**

```bash
git add sdks/pulsetrace-core/ infra/db/migrations/001_initial.sql
git commit -m "feat: finalize core data models and TimescaleDB DDL"
```

---

## Chunk 2: Phase 1 — SDKs (Tasks 1.1–1.4b)

---

### Task 1.1: SDK — pulsetrace-core (Tracer + SpanEmitter)

> Prerequisite: Task 0.6 complete (models finalized). The `SpanEmitter` protocol defined here must be STABLE before any framework SDK is published. Do not change its interface after first publish.

**Files:**
- Create: `sdks/pulsetrace-core/src/pulsetrace_core/plugin.py`
- Create: `sdks/pulsetrace-core/src/pulsetrace_core/context.py`
- Create: `sdks/pulsetrace-core/src/pulsetrace_core/tracer.py`
- Create: `sdks/pulsetrace-core/src/pulsetrace_core/exporter.py`
- Modify: `sdks/pulsetrace-core/src/pulsetrace_core/__init__.py`
- Create: `sdks/pulsetrace-core/tests/test_tracer.py`
- Create: `sdks/pulsetrace-core/tests/test_plugin.py`
- Create: `Docs/plugin-interface.md`

- [ ] **Step 1: Write failing tests for SpanEmitter protocol**

`sdks/pulsetrace-core/tests/test_plugin.py`:

```python
import pytest
from pulsetrace_core.plugin import SpanEmitter
from pulsetrace_core.models import Span, AgentNode
from pulsetrace_core.context import TraceContext
from uuid import uuid4
from datetime import datetime, timezone

class ConcreteEmitter:
    """Minimal conforming SpanEmitter implementation."""
    events: list[str] = []

    def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None:
        self.events.append("start")

    def on_message(self, ctx: TraceContext, msg: dict) -> None:
        self.events.append("message")

    def on_tool_call(self, ctx: TraceContext, span: Span) -> None:
        self.events.append("tool_call")

    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None:
        self.events.append("end")


class TestSpanEmitterProtocol:
    def test_concrete_impl_satisfies_protocol(self):
        emitter = ConcreteEmitter()
        assert isinstance(emitter, SpanEmitter)

    def test_missing_method_fails_protocol_check(self):
        class IncompleteEmitter:
            def on_agent_start(self, ctx, agent): pass
            # missing on_message, on_tool_call, on_agent_end

        assert not isinstance(IncompleteEmitter(), SpanEmitter)
```

- [ ] **Step 2: Run — expect FAIL**

```bash
cd sdks/pulsetrace-core && pytest tests/test_plugin.py -v
```

- [ ] **Step 3: Implement `plugin.py`**

```python
# sdks/pulsetrace-core/src/pulsetrace_core/plugin.py
from typing import Protocol, runtime_checkable
from .models import Span, AgentNode

@runtime_checkable
class SpanEmitter(Protocol):
    """
    Semver-stable plugin protocol. Implement this to integrate any framework.
    BREAKING CHANGES require a major version bump with a migration guide.
    Additive changes (new methods with defaults) are minor version only.
    """
    def on_agent_start(self, ctx: "TraceContext", agent: AgentNode) -> None: ...
    def on_message(self, ctx: "TraceContext", msg: dict) -> None: ...
    def on_tool_call(self, ctx: "TraceContext", span: Span) -> None: ...
    def on_agent_end(self, ctx: "TraceContext", agent: AgentNode) -> None: ...
```

- [ ] **Step 4: Implement `context.py`**

```python
# sdks/pulsetrace-core/src/pulsetrace_core/context.py
import uuid
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class TraceContext:
    trace_id: uuid.UUID = field(default_factory=uuid.uuid4)
    span_id: uuid.UUID = field(default_factory=uuid.uuid4)
    session_id: uuid.UUID = field(default_factory=uuid.uuid4)
    parent_span_id: Optional[uuid.UUID] = None

    def traceparent(self) -> str:
        """W3C traceparent header value."""
        return f"00-{self.trace_id.hex}-{self.span_id.hex[:16]}-01"

    def child(self) -> "TraceContext":
        """Create a child context inheriting trace_id and session_id."""
        return TraceContext(
            trace_id=self.trace_id,
            span_id=uuid.uuid4(),
            session_id=self.session_id,
            parent_span_id=self.span_id,
        )

    @classmethod
    def from_traceparent(cls, header: str, session_id: Optional[uuid.UUID] = None) -> "TraceContext":
        """Parse W3C traceparent header."""
        parts = header.split("-")
        if len(parts) != 4 or parts[0] != "00":
            raise ValueError(f"Invalid traceparent: {header}")
        return cls(
            trace_id=uuid.UUID(parts[1]),
            span_id=uuid.uuid4(),
            session_id=session_id or uuid.uuid4(),
            parent_span_id=uuid.UUID(parts[2].ljust(32, "0")),
        )
```

- [ ] **Step 5: Write failing tracer tests**

`sdks/pulsetrace-core/tests/test_tracer.py`:

```python
import pytest
import asyncio
from unittest.mock import MagicMock, patch
from pulsetrace_core.tracer import Tracer
from pulsetrace_core.models import Span

class TestTracer:
    def test_context_manager_creates_span(self):
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter)
        with tracer.start_span(
            agent_id="agent-1", agent_name="Planner",
            framework="langgraph", operation_type="llm_call"
        ) as span:
            assert isinstance(span, Span)
            span.input_tokens = 100
            span.output_tokens = 50

        mock_exporter.export.assert_called_once()
        exported = mock_exporter.export.call_args[0][0]
        assert exported.input_tokens == 100

    def test_payload_capture_requires_env_flag(self):
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter, capture_payloads=False)
        with tracer.start_span(
            agent_id="a", agent_name="A",
            framework="custom", operation_type="tool_call"
        ) as span:
            span.input_payload = {"prompt": "secret data"}

        exported = mock_exporter.export.call_args[0][0]
        assert exported.input_payload is None  # not captured

    def test_payload_capture_when_enabled(self):
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter, capture_payloads=True)
        with tracer.start_span(
            agent_id="a", agent_name="A",
            framework="custom", operation_type="tool_call"
        ) as span:
            span.input_payload = {"prompt": "data"}

        exported = mock_exporter.export.call_args[0][0]
        assert exported.input_payload == {"prompt": "data"}

    def test_error_span_captures_exception(self):
        mock_exporter = MagicMock()
        tracer = Tracer(exporter=mock_exporter)
        with pytest.raises(ValueError):
            with tracer.start_span(
                agent_id="a", agent_name="A",
                framework="autogen", operation_type="llm_call"
            ) as span:
                raise ValueError("LLM timeout")

        exported = mock_exporter.export.call_args[0][0]
        assert exported.status == "error"
        assert "LLM timeout" in exported.error_message
```

- [ ] **Step 6: Run — expect FAIL**

```bash
cd sdks/pulsetrace-core && pytest tests/test_tracer.py -v
```

- [ ] **Step 7: Implement `tracer.py`**

```python
# sdks/pulsetrace-core/src/pulsetrace_core/tracer.py
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Optional, Generator
from .models import Span
from .context import TraceContext
from .exporter import SpanExporter

class Tracer:
    def __init__(
        self,
        exporter: "SpanExporter",
        capture_payloads: Optional[bool] = None,
        session_id: Optional[uuid.UUID] = None,
    ):
        self._exporter = exporter
        self._capture_payloads = capture_payloads
        if self._capture_payloads is None:
            self._capture_payloads = os.getenv("PULSETRACE_CAPTURE_PAYLOADS", "false").lower() == "true"
        self._redact = os.getenv("PULSETRACE_REDACT_PAYLOADS", "false").lower() == "true"
        self._session_id = session_id or uuid.uuid4()

    @contextmanager
    def start_span(
        self,
        agent_id: str,
        agent_name: str,
        framework: str,
        operation_type: str,
        parent_ctx: Optional[TraceContext] = None,
        trace_id: Optional[uuid.UUID] = None,
    ) -> Generator[Span, None, None]:
        ctx = parent_ctx.child() if parent_ctx else TraceContext(session_id=self._session_id)
        if trace_id:
            ctx.trace_id = trace_id

        span = Span(
            span_id=ctx.span_id,
            trace_id=ctx.trace_id,
            parent_span_id=ctx.parent_span_id,
            session_id=ctx.session_id,
            agent_id=agent_id,
            agent_name=agent_name,
            framework=framework,
            operation_type=operation_type,
            start_time=datetime.now(tz=timezone.utc),
        )
        try:
            yield span
            span.end_time = datetime.now(tz=timezone.utc)
            span.duration_ms = (span.end_time - span.start_time).total_seconds() * 1000
        except Exception as e:
            span.status = "error"
            span.error_message = str(e)
            span.end_time = datetime.now(tz=timezone.utc)
            raise
        finally:
            if not self._capture_payloads:
                span.input_payload = None
                span.output_payload = None
            elif self._redact:
                for field in ("input_payload", "output_payload"):
                    payload = getattr(span, field)
                    if payload is not None:
                        size = len(str(payload).encode())
                        setattr(span, field, {"redacted": True, "size_bytes": size})
            self._exporter.export(span)
```

- [ ] **Step 7b: Implement async span queue with flush interval**

`sdks/pulsetrace-core/src/pulsetrace_core/queue.py`:

```python
# sdks/pulsetrace-core/src/pulsetrace_core/queue.py
import asyncio
import os
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .models import Span
    from .exporter import SpanExporter

class AsyncSpanQueue:
    """
    Thread-safe async queue that flushes spans on a configurable interval
    or when the batch size reaches a maximum.
    Use this when multiple coroutines emit spans concurrently.
    """
    def __init__(
        self,
        exporter: "SpanExporter",
        flush_interval_ms: int = 500,
        max_batch_size: int = 100,
    ):
        self._exporter = exporter
        self._interval = flush_interval_ms / 1000
        self._max_batch = max_batch_size
        self._queue: asyncio.Queue["Span"] = asyncio.Queue()
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        self._task = asyncio.ensure_future(self._flush_loop())

    async def enqueue(self, span: "Span") -> None:
        await self._queue.put(span)
        if self._queue.qsize() >= self._max_batch:
            await self._flush()

    async def _flush(self) -> None:
        batch: list["Span"] = []
        while not self._queue.empty():
            try:
                batch.append(self._queue.get_nowait())
            except asyncio.QueueEmpty:
                break
        for span in batch:
            self._exporter.export(span)

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            await self._flush()

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        await self._flush()
```

`sdks/pulsetrace-core/tests/test_queue.py`:

```python
import pytest, asyncio
from unittest.mock import MagicMock
from pulsetrace_core.queue import AsyncSpanQueue
from pulsetrace_core.models import Span
from uuid import uuid4
from datetime import datetime, timezone

def make_span():
    return Span(
        span_id=uuid4(), trace_id=uuid4(), session_id=uuid4(),
        agent_id="a", agent_name="A", framework="custom",
        operation_type="llm_call", start_time=datetime.now(tz=timezone.utc)
    )

@pytest.mark.asyncio
async def test_queue_flushes_on_interval():
    mock_exporter = MagicMock()
    queue = AsyncSpanQueue(exporter=mock_exporter, flush_interval_ms=50)
    await queue.start()
    await queue.enqueue(make_span())
    await asyncio.sleep(0.1)
    mock_exporter.export.assert_called_once()
    await queue.stop()

@pytest.mark.asyncio
async def test_queue_flushes_at_max_batch():
    mock_exporter = MagicMock()
    queue = AsyncSpanQueue(exporter=mock_exporter, flush_interval_ms=10000, max_batch_size=3)
    await queue.start()
    for _ in range(3):
        await queue.enqueue(make_span())
    assert mock_exporter.export.call_count == 3
    await queue.stop()
```

- [ ] **Step 8: Implement `exporter.py`** (OTel OTLP HTTP + gRPC wrappers)

```python
# sdks/pulsetrace-core/src/pulsetrace_core/exporter.py
import os
from abc import ABC, abstractmethod
from .models import Span

class SpanExporter(ABC):
    @abstractmethod
    def export(self, span: Span) -> None: ...

class OTLPHTTPExporter(SpanExporter):
    """HTTP/JSON OTLP exporter to Go collector :4318."""
    def __init__(self, endpoint: Optional[str] = None):
        self._endpoint = endpoint or os.getenv(
            "OTEL_EXPORTER_OTLP_ENDPOINT",
            "http://localhost:4318"
        )

    def export(self, span: Span) -> None:
        import urllib.request, json
        url = f"{self._endpoint}/v1/traces"
        payload = self._span_to_otlp(span)
        data = json.dumps(payload).encode()
        req = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        try:
            urllib.request.urlopen(req, timeout=2)
        except Exception:
            pass  # fire-and-forget; never block the agent

    def _span_to_otlp(self, span: Span) -> dict:
        """Convert PulseTrace Span to OTLP JSON format."""
        attrs = list(span.otel_attributes.items())
        attrs += [
            ("pt.agent.id", span.agent_id),
            ("pt.agent.name", span.agent_name),
            ("pt.agent.framework", span.framework),
            ("pt.session.id", str(span.session_id)),
            ("gen_ai.request.model", span.model or ""),
            ("gen_ai.usage.input_tokens", span.input_tokens or 0),
            ("gen_ai.usage.output_tokens", span.output_tokens or 0),
            ("pt.cost.usd", span.cost_usd or 0.0),
        ]
        return {
            "resourceSpans": [{
                "scopeSpans": [{
                    "spans": [{
                        "traceId": span.trace_id.hex,
                        "spanId": span.span_id.hex[:16],
                        "parentSpanId": span.parent_span_id.hex[:16] if span.parent_span_id else "",
                        "name": f"{span.agent_name}.{span.operation_type}",
                        "startTimeUnixNano": int(span.start_time.timestamp() * 1e9),
                        "endTimeUnixNano": int(span.end_time.timestamp() * 1e9) if span.end_time else 0,
                        "status": {"code": 2 if span.status == "error" else 1},
                        "attributes": [
                            {"key": k, "value": {"stringValue": str(v)}}
                            for k, v in attrs
                        ],
                    }]
                }]
            }]
        }
```

- [ ] **Step 9: Run all tests — expect PASS**

```bash
cd sdks/pulsetrace-core && pytest tests/ -v --tb=short
```

Expected: All tests pass. Minimum 80% coverage.

```bash
pytest tests/ --cov=src/pulsetrace_core --cov-report=term-missing
```

- [ ] **Step 10: Write `Docs/plugin-interface.md`** — stable SpanEmitter protocol docs with semver guarantee, example implementation, migration guide template for breaking changes.

- [ ] **Step 11: Write GitHub Actions PyPI publish workflow**

Create `.github/workflows/publish.yml`:

```yaml
name: Publish to PyPI
on:
  push:
    tags: ["sdks/*/v*"]
jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - name: Resolve package from tag
        id: pkg
        run: echo "pkg=$(echo '${{ github.ref_name }}' | sed 's|sdks/\(.*\)/v.*|\1|')" >> $GITHUB_OUTPUT
      - run: cd sdks/${{ steps.pkg.outputs.pkg }} && pip install build twine && python -m build && twine upload dist/*
        env:
          TWINE_USERNAME: __token__
          TWINE_PASSWORD: ${{ secrets.PYPI_TOKEN }}
```

- [ ] **Step 12: Publish initial `v0.1.0` to PyPI** (manual first time; CI via tag push after)

```bash
cd sdks/pulsetrace-core
pip install build twine && python -m build && twine upload dist/*
```

- [ ] **Step 13: Commit**

```bash
git add sdks/pulsetrace-core/ Docs/plugin-interface.md
git commit -m "feat(sdk): implement pulsetrace-core with SpanEmitter protocol, Tracer, OTLP exporter"
```

---

### Task 1.2: SDK — pulsetrace-langgraph

> Prerequisite: Task 1.1 complete AND Task 0.3 (spike) complete. The spike results determine exactly which hooks are available.

**Files:**
- Create: `sdks/pulsetrace-langgraph/pyproject.toml`
- Create: `sdks/pulsetrace-langgraph/src/pulsetrace_langgraph/__init__.py`
- Create: `sdks/pulsetrace-langgraph/src/pulsetrace_langgraph/hooks.py`
- Create: `sdks/pulsetrace-langgraph/tests/test_hooks.py`

- [ ] **Step 1: Write failing tests (mocked LangGraph)**

`sdks/pulsetrace-langgraph/tests/test_hooks.py`:

```python
import pytest
from unittest.mock import MagicMock, patch
from uuid import uuid4

# Mock LangGraph types so tests run without langgraph installed
import sys
langgraph_mock = MagicMock()
sys.modules.setdefault("langgraph", langgraph_mock)
sys.modules.setdefault("langgraph.graph", langgraph_mock.graph)

from pulsetrace_langgraph.hooks import LangGraphTracer
from pulsetrace_core.models import Span


class TestLangGraphTracer:
    def test_implements_span_emitter_protocol(self):
        from pulsetrace_core.plugin import SpanEmitter
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter, session_id=uuid4())
        assert isinstance(tracer, SpanEmitter)

    def test_on_agent_start_emits_span(self):
        from pulsetrace_core.context import TraceContext
        from pulsetrace_core.models import AgentNode
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="planner", agent_name="PlannerNode", framework="langgraph")
        tracer.on_agent_start(ctx, node)
        # span should be created but not exported yet (pending end)
        assert "planner" in tracer._active_spans

    def test_on_agent_end_exports_span(self):
        from pulsetrace_core.context import TraceContext
        from pulsetrace_core.models import AgentNode
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="planner", agent_name="PlannerNode", framework="langgraph")
        tracer.on_agent_start(ctx, node)
        tracer.on_agent_end(ctx, node)
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.framework == "langgraph"
        assert span.agent_id == "planner"

    def test_handoff_edge_emitted_on_message(self):
        from pulsetrace_core.context import TraceContext
        exporter = MagicMock()
        tracer = LangGraphTracer(exporter=exporter)
        ctx = TraceContext()
        msg = {
            "source_agent_id": "planner",
            "target_agent_id": "executor",
            "content": "Go do the thing",
        }
        tracer.on_message(ctx, msg)
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "handoff"
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `hooks.py`**

```python
# sdks/pulsetrace-langgraph/src/pulsetrace_langgraph/hooks.py
import uuid
from datetime import datetime, timezone
from typing import Optional
from pulsetrace_core.plugin import SpanEmitter
from pulsetrace_core.models import Span, AgentNode
from pulsetrace_core.context import TraceContext
from pulsetrace_core.exporter import SpanExporter


class LangGraphTracer:
    """
    SpanEmitter implementation for LangGraph StateGraph/AsyncStateGraph.

    Usage:
        from pulsetrace_langgraph import instrument
        app = instrument(graph.compile(), exporter=OTLPHTTPExporter())
    """
    def __init__(self, exporter: SpanExporter, session_id: Optional[uuid.UUID] = None):
        self._exporter = exporter
        self._session_id = session_id or uuid.uuid4()
        self._active_spans: dict[str, tuple[Span, TraceContext]] = {}

    def on_agent_start(self, ctx: TraceContext, agent: AgentNode) -> None:
        span = Span(
            span_id=ctx.span_id,
            trace_id=ctx.trace_id,
            parent_span_id=ctx.parent_span_id,
            session_id=ctx.session_id,
            agent_id=agent.agent_id,
            agent_name=agent.agent_name,
            agent_role=agent.agent_role,
            framework="langgraph",
            operation_type="llm_call",
            start_time=datetime.now(tz=timezone.utc),
        )
        self._active_spans[agent.agent_id] = (span, ctx)

    def on_message(self, ctx: TraceContext, msg: dict) -> None:
        span = Span(
            span_id=uuid.uuid4(),
            trace_id=ctx.trace_id,
            parent_span_id=ctx.span_id,
            session_id=ctx.session_id,
            agent_id=msg.get("source_agent_id", "unknown"),
            agent_name=msg.get("source_agent_id", "unknown"),
            framework="langgraph",
            operation_type="handoff",
            start_time=datetime.now(tz=timezone.utc),
            end_time=datetime.now(tz=timezone.utc),
            otel_attributes={
                "pt.handoff.target": msg.get("target_agent_id", ""),
            }
        )
        span.duration_ms = 0.0
        self._exporter.export(span)

    def on_tool_call(self, ctx: TraceContext, span: Span) -> None:
        span.framework = "langgraph"
        self._exporter.export(span)

    def on_agent_end(self, ctx: TraceContext, agent: AgentNode) -> None:
        entry = self._active_spans.pop(agent.agent_id, None)
        if entry is None:
            return
        span, _ = entry
        span.end_time = datetime.now(tz=timezone.utc)
        span.duration_ms = (span.end_time - span.start_time).total_seconds() * 1000
        self._exporter.export(span)
```

- [ ] **Step 4: Write `pyproject.toml`** (depends on `pulsetrace-core>=0.1.0`, `langgraph>=0.1`)

- [ ] **Step 5: Write end-to-end test** with a real 3-node LangGraph workflow (requires `langgraph` installed)

```bash
pip install langgraph
pytest tests/ -v -m e2e
```

- [ ] **Step 6: Run all tests**

```bash
cd sdks/pulsetrace-langgraph && pytest tests/ -v --tb=short
```

- [ ] **Step 7: Publish to PyPI and commit**

```bash
git add sdks/pulsetrace-langgraph/
git commit -m "feat(sdk): implement pulsetrace-langgraph SpanEmitter"
```

---

### Task 1.3: SDK — pulsetrace-autogen

> Same pattern as 1.2. Key difference: `ConversableAgent` reply hook + `GroupChat` routing.

**Files:**
- Create: `sdks/pulsetrace-autogen/pyproject.toml`
- Create: `sdks/pulsetrace-autogen/src/pulsetrace_autogen/hooks.py`
- Create: `sdks/pulsetrace-autogen/tests/test_hooks.py`

- [ ] **Step 1: Write failing tests (mocked AutoGen)**

`sdks/pulsetrace-autogen/tests/test_hooks.py`:

```python
import sys
from unittest.mock import MagicMock
autogen_mock = MagicMock()
sys.modules.setdefault("autogen", autogen_mock)

from pulsetrace_autogen.hooks import AutoGenTracer
from pulsetrace_core.plugin import SpanEmitter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode
from uuid import uuid4

class TestAutoGenTracer:
    def test_implements_span_emitter_protocol(self):
        exporter = MagicMock()
        tracer = AutoGenTracer(exporter=exporter)
        assert isinstance(tracer, SpanEmitter)

    def test_message_send_emits_span(self):
        exporter = MagicMock()
        tracer = AutoGenTracer(exporter=exporter)
        ctx = TraceContext()
        tracer.on_message(ctx, {
            "event": "message_send",
            "source_agent_id": "alice",
            "target_agent_id": "bob",
            "content": "Hello Bob",
        })
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "message_send"
        assert span.agent_id == "alice"

    def test_groupchat_routing_emits_handoff(self):
        exporter = MagicMock()
        tracer = AutoGenTracer(exporter=exporter)
        ctx = TraceContext()
        tracer.on_message(ctx, {
            "event": "handoff",
            "source_agent_id": "manager",
            "target_agent_id": "researcher",
            "content": "Research this topic",
        })
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "handoff"

    def test_user_proxy_tool_execution_captured(self):
        """UserProxyAgent tool execution must emit a tool_call span."""
        from pulsetrace_core.models import Span
        exporter = MagicMock()
        tracer = AutoGenTracer(exporter=exporter)
        ctx = TraceContext()
        tool_span = Span(
            span_id=uuid4(), trace_id=ctx.trace_id, session_id=ctx.session_id,
            agent_id="user_proxy", agent_name="UserProxy",
            framework="autogen", operation_type="tool_call",
            start_time=__import__("datetime").datetime.now(
                tz=__import__("datetime").timezone.utc),
            otel_attributes={"pt.tool.name": "python_repl"}
        )
        tracer.on_tool_call(ctx, tool_span)
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "tool_call"
        assert span.otel_attributes.get("pt.tool.name") == "python_repl"

    def test_llm_call_captures_token_counts(self):
        exporter = MagicMock()
        tracer = AutoGenTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="alice", agent_name="Alice", framework="autogen")
        tracer.on_agent_start(ctx, node)
        # Simulate LLM reply with token metadata
        tracer.record_llm_call(
            agent_id="alice", ctx=ctx,
            model="gpt-4o", input_tokens=200, output_tokens=100
        )
        assert exporter.export.call_count >= 1
        calls = [c[0][0] for c in exporter.export.call_args_list]
        llm_spans = [s for s in calls if s.operation_type == "llm_call"]
        assert len(llm_spans) == 1
        assert llm_spans[0].input_tokens == 200
        assert llm_spans[0].model == "gpt-4o"
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `hooks.py`**

Key hooks to implement:
- `register_reply` hook on `ConversableAgent` → captures message pairs as `message_send` + `message_receive` spans
- `GroupChatManager` post-message hook → captures routing decisions as `handoff` spans
- `UserProxyAgent` tool execution hook → captures `tool_call` spans with tool name
- LLM call intercept → `record_llm_call()` helper capturing `gen_ai.request.model`, `input_tokens`, `output_tokens`

- [ ] **Step 4: End-to-end test** — real 2-agent AutoGen conversation (Alice → Bob → Alice)

- [ ] **Step 5: Run all tests and publish**

```bash
cd sdks/pulsetrace-autogen && pytest tests/ -v
git add sdks/pulsetrace-autogen/
git commit -m "feat(sdk): implement pulsetrace-autogen SpanEmitter"
```

---

### Task 1.4: SDK — pulsetrace-crewai

> Same pattern. Key: `Task` lifecycle hooks + `Crew` kickoff/completion + role attribution.

**Files:**
- Create: `sdks/pulsetrace-crewai/pyproject.toml`
- Create: `sdks/pulsetrace-crewai/src/pulsetrace_crewai/hooks.py`
- Create: `sdks/pulsetrace-crewai/tests/test_hooks.py`

- [ ] **Step 1: Write failing tests (mocked CrewAI)**

`sdks/pulsetrace-crewai/tests/test_hooks.py`:

```python
import sys
from unittest.mock import MagicMock
sys.modules.setdefault("crewai", MagicMock())

from pulsetrace_crewai.hooks import CrewAITracer
from pulsetrace_core.plugin import SpanEmitter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode
from uuid import uuid4

class TestCrewAITracer:
    def test_implements_span_emitter_protocol(self):
        assert isinstance(CrewAITracer(exporter=MagicMock()), SpanEmitter)

    def test_task_lifecycle_emits_llm_call_span(self):
        exporter = MagicMock()
        tracer = CrewAITracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="researcher", agent_name="Researcher",
                         agent_role="researcher", framework="crewai")
        tracer.on_agent_start(ctx, node)
        tracer.on_agent_end(ctx, node)
        span = exporter.export.call_args[0][0]
        assert span.framework == "crewai"
        assert span.agent_role == "researcher"

    def test_crew_kickoff_emits_decision_span(self):
        exporter = MagicMock()
        tracer = CrewAITracer(exporter=exporter)
        ctx = TraceContext()
        tracer.on_crew_kickoff(ctx, workflow_name="ContentCreationCrew")
        exporter.export.assert_called_once()
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "decision"
        assert span.otel_attributes.get("pt.workflow.name") == "ContentCreationCrew"

    def test_tool_call_emits_tool_span_with_name(self):
        from pulsetrace_core.models import Span
        import datetime
        exporter = MagicMock()
        tracer = CrewAITracer(exporter=exporter)
        ctx = TraceContext()
        tool_span = Span(
            span_id=uuid4(), trace_id=ctx.trace_id, session_id=ctx.session_id,
            agent_id="researcher", agent_name="Researcher",
            framework="crewai", operation_type="tool_call",
            start_time=datetime.datetime.now(tz=datetime.timezone.utc),
            otel_attributes={"pt.tool.name": "web_search"}
        )
        tracer.on_tool_call(ctx, tool_span)
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "tool_call"
        assert span.otel_attributes["pt.tool.name"] == "web_search"
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `hooks.py`**

Key hooks:
- `before_kickoff` / `after_kickoff` on `Crew` → `decision` span
- `before_task` / `after_task` on `Task` lifecycle → `llm_call` spans
- `step_callback` on `Agent` → captures each execution step
- CrewAI tool use → `tool_call` span

- [ ] **Step 4: End-to-end test** — real 2-agent Crew (Researcher + Writer)

- [ ] **Step 5: Run all tests and publish**

```bash
cd sdks/pulsetrace-crewai && pytest tests/ -v
git add sdks/pulsetrace-crewai/
git commit -m "feat(sdk): implement pulsetrace-crewai SpanEmitter"
```

---

### Task 1.4b: SDK — pulsetrace-openai-agents

> Same pattern. Key: OpenAI Agents SDK `Runner` + `Agent` lifecycle hooks.

**Files:**
- Create: `sdks/pulsetrace-openai-agents/pyproject.toml`
- Create: `sdks/pulsetrace-openai-agents/src/pulsetrace_openai_agents/hooks.py`
- Create: `sdks/pulsetrace-openai-agents/tests/test_hooks.py`

- [ ] **Step 1: Write failing tests (mocked OpenAI Agents SDK)**

`sdks/pulsetrace-openai-agents/tests/test_hooks.py`:

```python
import sys
from unittest.mock import MagicMock
sys.modules.setdefault("agents", MagicMock())  # openai-agents SDK module

from pulsetrace_openai_agents.hooks import OpenAIAgentsTracer
from pulsetrace_core.plugin import SpanEmitter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode, Span
from uuid import uuid4
import datetime

def now():
    return datetime.datetime.now(tz=datetime.timezone.utc)

class TestOpenAIAgentsTracer:
    def test_implements_span_emitter_protocol(self):
        assert isinstance(OpenAIAgentsTracer(exporter=MagicMock()), SpanEmitter)

    def test_runner_step_emits_llm_call_span(self):
        exporter = MagicMock()
        tracer = OpenAIAgentsTracer(exporter=exporter)
        ctx = TraceContext()
        node = AgentNode(agent_id="triage_agent", agent_name="TriageAgent",
                         framework="openai-agents")
        tracer.on_agent_start(ctx, node)
        tracer.on_agent_end(ctx, node)
        span = exporter.export.call_args[0][0]
        assert span.framework == "openai-agents" or span.framework == "custom"
        assert span.agent_id == "triage_agent"

    def test_handoff_emits_handoff_span(self):
        exporter = MagicMock()
        tracer = OpenAIAgentsTracer(exporter=exporter)
        ctx = TraceContext()
        tracer.on_message(ctx, {
            "event": "handoff",
            "source_agent_id": "triage_agent",
            "target_agent_id": "billing_agent",
            "content": "Routing to billing",
        })
        span = exporter.export.call_args[0][0]
        assert span.operation_type == "handoff"
        assert span.agent_id == "triage_agent"

    def test_tool_call_span_includes_tool_name(self):
        exporter = MagicMock()
        tracer = OpenAIAgentsTracer(exporter=exporter)
        ctx = TraceContext()
        tool_span = Span(
            span_id=uuid4(), trace_id=ctx.trace_id, session_id=ctx.session_id,
            agent_id="billing_agent", agent_name="BillingAgent",
            framework="openai-agents", operation_type="tool_call",
            start_time=now(),
            otel_attributes={"pt.tool.name": "lookup_invoice"}
        )
        tracer.on_tool_call(ctx, tool_span)
        span = exporter.export.call_args[0][0]
        assert span.otel_attributes["pt.tool.name"] == "lookup_invoice"

    def test_llm_call_captures_model_and_tokens(self):
        exporter = MagicMock()
        tracer = OpenAIAgentsTracer(exporter=exporter)
        ctx = TraceContext()
        tracer.record_llm_response(
            ctx=ctx, agent_id="billing_agent",
            model="gpt-4o-mini", input_tokens=150, output_tokens=80
        )
        span = exporter.export.call_args[0][0]
        assert span.model == "gpt-4o-mini"
        assert span.input_tokens == 150
        assert span.output_tokens == 80
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `hooks.py`**

Key hooks:
- `Runner` `on_agent_start` / `on_agent_end` lifecycle callbacks
- `Agent.tool_use` callback → `tool_call` spans
- Handoff detection via `Runner` step event → `handoff` spans

- [ ] **Step 4: End-to-end test** — real 2-agent OpenAI Agents workflow

- [ ] **Step 5: Run all tests and publish**

```bash
cd sdks/pulsetrace-openai-agents && pytest tests/ -v
git add sdks/pulsetrace-openai-agents/
git commit -m "feat(sdk): implement pulsetrace-openai-agents SpanEmitter"
```

---

## Chunk 3: Phase 1 — Collector + Storage (Tasks 1.5, 1.6, 1.10)

---

### Task 1.5: Span Collector — Python Placeholder

> Ships in Month 1. Same OTLP interface as Go collector. Lower throughput but unblocks Analyzer and Eval Engine immediately.

**Files:**
- Create: `collector/placeholder/main.py`
- Create: `collector/placeholder/receiver.py`
- Create: `collector/placeholder/publisher.py`
- Create: `collector/placeholder/Dockerfile`
- Create: `collector/placeholder/tests/test_receiver.py`

- [ ] **Step 1: Write failing tests**

`collector/placeholder/tests/test_receiver.py`:

```python
import pytest
import asyncio
from unittest.mock import AsyncMock, patch

class TestOTLPReceiver:
    @pytest.mark.asyncio
    async def test_valid_span_batch_published_to_redis(self):
        """A valid OTLP HTTP payload is batched and published."""
        from collector.placeholder.receiver import OTLPHTTPReceiver
        mock_publisher = AsyncMock()
        receiver = OTLPHTTPReceiver(publisher=mock_publisher, batch_window_ms=10)
        payload = {
            "resourceSpans": [{
                "scopeSpans": [{
                    "spans": [{
                        "traceId": "a" * 32,
                        "spanId": "b" * 16,
                        "name": "planner.llm_call",
                        "startTimeUnixNano": 1700000000000000000,
                        "attributes": [
                            {"key": "pt.agent.id", "value": {"stringValue": "agent-1"}},
                        ]
                    }]
                }]
            }]
        }
        await receiver.handle_spans(payload)
        await asyncio.sleep(0.05)  # allow batch window to flush
        mock_publisher.publish.assert_called_once()

    @pytest.mark.asyncio
    async def test_malformed_span_dropped_with_log(self):
        """Malformed spans are dropped; valid ones in same batch are published."""
        from collector.placeholder.receiver import OTLPHTTPReceiver
        mock_publisher = AsyncMock()
        receiver = OTLPHTTPReceiver(publisher=mock_publisher, batch_window_ms=10)
        # Missing required fields
        await receiver.handle_spans({"not": "valid"})
        await asyncio.sleep(0.05)
        mock_publisher.publish.assert_not_called()
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `receiver.py`**

```python
# collector/placeholder/receiver.py
import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)

class OTLPHTTPReceiver:
    def __init__(self, publisher, batch_window_ms: int = 100, max_batch_size: int = 500):
        self._publisher = publisher
        self._batch_window = batch_window_ms / 1000
        self._max_batch = max_batch_size
        self._pending: list[dict] = []
        self._lock = asyncio.Lock()
        asyncio.ensure_future(self._flush_loop())

    async def handle_spans(self, payload: Any) -> None:
        spans = self._extract_spans(payload)
        if not spans:
            return
        async with self._lock:
            self._pending.extend(spans)
            if len(self._pending) >= self._max_batch:
                await self._flush()

    def _extract_spans(self, payload: dict) -> list[dict]:
        try:
            spans = []
            for rs in payload.get("resourceSpans", []):
                for ss in rs.get("scopeSpans", []):
                    for s in ss.get("spans", []):
                        if not all(k in s for k in ("traceId", "spanId", "name")):
                            logger.warning("Dropping malformed span: missing required fields")
                            continue
                        spans.append(s)
            return spans
        except Exception as e:
            logger.error(f"Failed to parse OTLP payload: {e}")
            return []

    async def _flush(self) -> None:
        if not self._pending:
            return
        batch = self._pending[:]
        self._pending.clear()
        await self._publisher.publish(batch)

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(self._batch_window)
            async with self._lock:
                await self._flush()
```

- [ ] **Step 4: Implement `publisher.py`** (Redis Streams publish to `pt:stream:spans`)

```python
# collector/placeholder/publisher.py
import json
import redis.asyncio as redis

class RedisStreamPublisher:
    def __init__(self, redis_url: str = "redis://localhost:6379/0"):
        self._redis = redis.from_url(redis_url)

    async def publish(self, spans: list[dict]) -> None:
        for span in spans:
            await self._redis.xadd(
                "pt:stream:spans",
                {"data": json.dumps(span)},
                maxlen=100_000,
                approximate=True,
            )
```

- [ ] **Step 5: Implement gRPC receiver `:4317`**

```python
# collector/placeholder/receiver_grpc.py
# Uses grpcio + opentelemetry-proto to accept OTLP gRPC spans.
# Forwards extracted span dicts to the same RedisStreamPublisher.
import grpc
from concurrent import futures
from opentelemetry.proto.collector.trace.v1 import (
    trace_service_pb2, trace_service_pb2_grpc
)

class OTLPGRPCReceiver(trace_service_pb2_grpc.TraceServiceServicer):
    def __init__(self, publisher):
        self._publisher = publisher

    def Export(self, request, context):
        spans = []
        for rs in request.resource_spans:
            for ss in rs.scope_spans:
                for s in ss.spans:
                    spans.append({
                        "traceId": s.trace_id.hex(),
                        "spanId": s.span_id.hex(),
                        "name": s.name,
                        "startTimeUnixNano": s.start_time_unix_nano,
                        "attributes": [
                            {"key": a.key, "value": {"stringValue": a.value.string_value}}
                            for a in s.attributes
                        ]
                    })
        if spans:
            import asyncio
            asyncio.run(self._publisher.publish(spans))
        return trace_service_pb2.ExportTraceServiceResponse()

def serve_grpc(publisher, port: int = 4317):
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    trace_service_pb2_grpc.add_TraceServiceServicer_to_server(
        OTLPGRPCReceiver(publisher), server
    )
    server.add_insecure_port(f"[::]:{port}")
    server.start()
    return server
```

Install deps: `pip install grpcio opentelemetry-proto`

- [ ] **Step 6: Implement `main.py`** — start BOTH HTTP (`:4318` via uvicorn) and gRPC (`:4317`) receivers concurrently. Expose `/health` GET and `/metrics` GET (Prometheus counters: `spans_received_total`, `spans_dropped_total`).

- [ ] **Step 7: Throughput note** — Python placeholder targets ~1,000 spans/sec (sufficient for Months 1–3). No P99 SLO beyond "does not block the agent call." Document this limit in `Docs/load-testing/placeholder-baseline.md` for comparison with Go collector.

- [ ] **Step 8: Write `Dockerfile`**

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY . .
RUN pip install -e ".[grpc]"
EXPOSE 4317 4318
CMD ["python", "-m", "collector.placeholder.main"]
```

- [ ] **Step 9: Add placeholder to Docker Compose** (temporary — replaced by Go collector in Task 1.6)

Add to `infra/docker-compose.yml`:

```yaml
  collector:
    build: ../collector/placeholder
    ports:
      - "4317:4317"
      - "4318:4318"
    environment:
      - PULSETRACE_REDIS_URL=redis://redis:6379/0
    depends_on:
      redis:
        condition: service_healthy
    networks: [pulsetrace]
```

- [ ] **Step 10: Run all tests**

```bash
cd collector/placeholder && pytest tests/ -v --asyncio-mode=auto
```

- [ ] **Step 11: Commit**

```bash
git add collector/placeholder/ infra/docker-compose.yml
git commit -m "feat(collector): Python placeholder OTLP receiver — gRPC:4317 + HTTP:4318 (unblocks analyzer + eval)"
```

---

### Task 1.10: Storage Backend

> Prerequisite: Task 0.6 complete (DDL written). Sets up Docker Compose infra and shared DB/Redis clients.

**Files:**
- Create: `infra/docker-compose.yml`
- Create: `infra/docker-compose.override.yml`
- Create: `infra/.env.example`
- Create: `infra/Makefile`
- Create: `api/db.py`
- Create: `api/redis_client.py`

- [ ] **Step 1: Write `docker-compose.yml`** (core services only — no app services yet)

```yaml
services:
  timescaledb:
    image: timescale/timescaledb:latest-pg16
    environment:
      POSTGRES_USER: pulse
      POSTGRES_PASSWORD: pulse
      POSTGRES_DB: pulsetrace
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./db/migrations:/docker-entrypoint-initdb.d
    ports:
      - "5432:5432"
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U pulse -d pulsetrace"]
      interval: 5s
      timeout: 5s
      retries: 10
    networks:
      - pulsetrace

  redis:
    image: redis:7-alpine
    volumes:
      - redisdata:/data
    ports:
      - "6379:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 10
    networks:
      - pulsetrace

volumes:
  pgdata:
  redisdata:

networks:
  pulsetrace:
    driver: bridge
```

- [ ] **Step 2: Verify TimescaleDB + DDL startup**

```bash
cd infra && docker compose up timescaledb redis -d
sleep 10
docker compose exec timescaledb psql -U pulse -d pulsetrace -c "\dt"
```

Expected: All 7 tables created (spans, agent_events, workflow_traces, evaluation_results, agent_graphs, circuit_breaker_rules, circuit_breaker_events).

- [ ] **Step 3: Write `api/db.py`** — async SQLAlchemy pool

```python
# api/db.py
import os
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.getenv(
    "PULSETRACE_DB_URL",
    "postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace"
)

engine = create_async_engine(DATABASE_URL, pool_size=10, max_overflow=20)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
```

- [ ] **Step 4: Write integration test for DB connection**

```python
# api/tests/test_db.py
import pytest
import asyncio
from api.db import engine

@pytest.mark.asyncio
async def test_timescaledb_reachable():
    async with engine.begin() as conn:
        result = await conn.execute("SELECT 1")
        assert result.scalar() == 1

@pytest.mark.asyncio
async def test_spans_table_exists():
    async with engine.begin() as conn:
        result = await conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name='spans'"
        )
        assert result.scalar() == "spans"
```

- [ ] **Step 5: Run — expects PASS (against live Docker container)**

```bash
cd api && PULSETRACE_DB_URL=postgresql+asyncpg://pulse:pulse@localhost:5432/pulsetrace \
  pytest tests/test_db.py -v --asyncio-mode=auto
```

- [ ] **Step 6: Write `api/redis_client.py`** — async Redis client wrapper

```python
# api/redis_client.py
import os
import redis.asyncio as redis

REDIS_URL = os.getenv("PULSETRACE_REDIS_URL", "redis://redis:6379/0")
_client: redis.Redis | None = None

def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.from_url(REDIS_URL, decode_responses=True)
    return _client
```

- [ ] **Step 7: Write `.env.example`** — document ALL environment variables from `ARCHITECTURE.md §7.2`.

- [ ] **Step 8: Write `Makefile`**

```makefile
.PHONY: up down logs test

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f

test:
	cd ../sdks/pulsetrace-core && pytest tests/
	cd ../collector/placeholder && pytest tests/
	cd ../api && pytest tests/
```

- [ ] **Step 9: Commit**

```bash
git add infra/ api/db.py api/redis_client.py
git commit -m "feat(infra): Docker Compose for TimescaleDB + Redis with async DB/Redis clients"
```

---

### Task 1.6: Span Collector — Go Implementation

> Replaces Python placeholder in Month 3–5. Same external OTLP interface — no API or protocol changes.

**Files:**
- Create: `collector/go/go.mod`
- Create: `collector/go/main.go`
- Create: `collector/go/internal/receiver/grpc.go`
- Create: `collector/go/internal/receiver/http.go`
- Create: `collector/go/internal/processor/batch.go`
- Create: `collector/go/internal/processor/pool.go`
- Create: `collector/go/internal/publisher/redis.go`
- Create: `collector/go/pkg/plugin/processor.go`
- Create: `collector/go/Dockerfile`
- Create: `collector/go/tests/receiver_test.go`
- Create: `collector/go/tests/load_test.go`

- [ ] **Step 1: Initialize Go module**

```bash
cd collector/go
go mod init github.com/pulsetrace/collector
go get go.opentelemetry.io/collector/pdata@latest
go get github.com/redis/go-redis/v9@latest
go get github.com/prometheus/client_golang@latest
go get google.golang.org/grpc@latest
go get google.golang.org/protobuf@latest
```

- [ ] **Step 2: Define `SpanProcessor` plugin interface**

`collector/go/pkg/plugin/processor.go`:

```go
package plugin

import "context"

// Span is the internal span representation passed to processors.
type Span struct {
    TraceID       string
    SpanID        string
    ParentSpanID  string
    Name          string
    StartTimeNano int64
    EndTimeNano   int64
    Attributes    map[string]interface{}
    Status        int // 0=unset, 1=ok, 2=error
}

// SpanProcessor is the plugin interface for custom span analysis.
// Implementations are registered at startup via pulsetrace.config.yaml.
// Name() must return a unique identifier.
type SpanProcessor interface {
    OnSpan(ctx context.Context, span *Span) error
    Name() string
}
```

- [ ] **Step 3: Write failing Go tests**

`collector/go/tests/receiver_test.go`:

```go
package tests

import (
    "bytes"
    "encoding/json"
    "net/http"
    "net/http/httptest"
    "testing"
    "time"

    "github.com/pulsetrace/collector/internal/receiver"
    "github.com/pulsetrace/collector/internal/publisher"
)

func TestHTTPReceiverAcceptsValidOTLP(t *testing.T) {
    mockPublisher := publisher.NewMockPublisher()
    recv := receiver.NewHTTPReceiver(mockPublisher, 100*time.Millisecond, 500)

    payload := map[string]interface{}{
        "resourceSpans": []map[string]interface{}{
            {
                "scopeSpans": []map[string]interface{}{
                    {
                        "spans": []map[string]interface{}{
                            {
                                "traceId": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                                "spanId":  "bbbbbbbbbbbbbbbb",
                                "name":    "planner.llm_call",
                                "startTimeUnixNano": 1700000000000000000,
                            },
                        },
                    },
                },
            },
        },
    }
    body, _ := json.Marshal(payload)
    req := httptest.NewRequest(http.MethodPost, "/v1/traces", bytes.NewReader(body))
    req.Header.Set("Content-Type", "application/json")
    w := httptest.NewRecorder()

    recv.HandleHTTP(w, req)

    if w.Code != http.StatusOK {
        t.Errorf("expected 200 got %d", w.Code)
    }

    time.Sleep(200 * time.Millisecond) // wait for batch window
    if mockPublisher.PublishCount() == 0 {
        t.Error("expected at least one publish call")
    }
}

func TestHTTPReceiverDropsMalformedSpan(t *testing.T) {
    mockPublisher := publisher.NewMockPublisher()
    recv := receiver.NewHTTPReceiver(mockPublisher, 100*time.Millisecond, 500)

    payload := map[string]interface{}{"not": "otlp"}
    body, _ := json.Marshal(payload)
    req := httptest.NewRequest(http.MethodPost, "/v1/traces", bytes.NewReader(body))
    w := httptest.NewRecorder()

    recv.HandleHTTP(w, req)
    time.Sleep(200 * time.Millisecond)

    if mockPublisher.PublishCount() != 0 {
        t.Error("malformed payload should not produce publish calls")
    }
}
```

- [ ] **Step 4: Run — expect FAIL (packages not implemented)**

```bash
cd collector/go && go test ./tests/ -v
```

- [ ] **Step 5: Implement `internal/processor/pool.go`**

```go
package processor

import "sync"

// SpanPool recycles span map allocations to reduce GC pressure.
type SpanPool struct {
    pool sync.Pool
}

func NewSpanPool() *SpanPool {
    return &SpanPool{
        pool: sync.Pool{
            New: func() interface{} {
                return make(map[string]interface{}, 16)
            },
        },
    }
}

func (p *SpanPool) Get() map[string]interface{} {
    return p.pool.Get().(map[string]interface{})
}

func (p *SpanPool) Put(m map[string]interface{}) {
    for k := range m {
        delete(m, k)
    }
    p.pool.Put(m)
}
```

- [ ] **Step 6: Implement `internal/processor/batch.go`** — configurable batch window with `sync.Mutex` and worker pool pattern.

- [ ] **Step 7: Implement `internal/receiver/http.go`** — HTTP/JSON OTLP receiver using `net/http`.

- [ ] **Step 8: Implement `internal/receiver/grpc.go`** — gRPC OTLP receiver using `google.golang.org/grpc`.

- [ ] **Step 9: Implement `internal/publisher/redis.go`** — Redis Streams publish with protobuf serialization. Implement backpressure: block when stream length exceeds 100K.

- [ ] **Step 10: Implement `/health` and `/metrics` endpoints** in `main.go`.

- [ ] **Step 11: Run unit tests**

```bash
cd collector/go && go test ./... -v
```

Expected: All tests pass.

- [ ] **Step 12: Write and run load test**

`collector/go/tests/load_test.go`:

```go
func BenchmarkCollector10KSpansPerSecond(b *testing.B) {
    // Target: 10,000 spans/sec, P99 < 5ms
    // Measure: end-to-end from HTTP POST to Redis XADD
}
```

```bash
cd collector/go && go test -bench=BenchmarkCollector10KSpansPerSecond -benchtime=30s -v
```

Expected: P99 < 5ms at 10K spans/sec on 2-core hardware.

- [ ] **Step 13: Write `Dockerfile`** — multi-stage Go build

```dockerfile
FROM golang:1.22 AS builder
WORKDIR /build
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -o collector ./main.go

FROM gcr.io/distroless/static:nonroot
COPY --from=builder /build/collector /collector
EXPOSE 4317 4318
ENTRYPOINT ["/collector"]
```

- [ ] **Step 14: Update Docker Compose** — replace Python placeholder with Go collector in `collector` service.

- [ ] **Step 15: Commit**

```bash
git add collector/go/ infra/docker-compose.yml
git commit -m "feat(collector): Go span collector replaces Python placeholder — 10K spans/sec"
```

---

## Chunk 4: Phase 1 — Analyzer + Eval Engine (Tasks 1.7–1.9b)

---

### Task 1.7: Agent Graph Analyzer

> Prerequisite: Tasks 1.5 (collector) and 1.10 (storage) complete.

**Files:**
- Create: `analyzer/algorithms/dfs.py`
- Create: `analyzer/algorithms/sha256.py`
- Create: `analyzer/algorithms/bfs.py`
- Create: `analyzer/algorithms/fsm.py`
- Create: `analyzer/graph.py`
- Create: `analyzer/storage.py`
- Create: `analyzer/main.py`
- Create: `analyzer/Dockerfile`
- Create: `analyzer/tests/test_dfs.py`
- Create: `analyzer/tests/test_sha256.py`
- Create: `analyzer/tests/test_bfs.py`
- Create: `analyzer/tests/test_fsm.py`

- [ ] **Step 1: Write failing tests for DFS cycle detection**

`analyzer/tests/test_dfs.py`:

```python
import pytest
from analyzer.algorithms.dfs import detect_cycles

class TestDFSCycleDetection:
    def test_no_cycle_in_linear_graph(self):
        edges = [("a", "b"), ("b", "c")]
        cycles = detect_cycles(edges)
        assert cycles == []

    def test_simple_cycle_detected(self):
        edges = [("a", "b"), ("b", "c"), ("c", "a")]
        cycles = detect_cycles(edges)
        assert len(cycles) == 1
        assert set(cycles[0]) == {"a", "b", "c"}

    def test_self_loop_detected(self):
        edges = [("a", "a")]
        cycles = detect_cycles(edges)
        assert len(cycles) == 1

    def test_multiple_cycles_detected(self):
        edges = [("a", "b"), ("b", "a"), ("c", "d"), ("d", "c")]
        cycles = detect_cycles(edges)
        assert len(cycles) >= 2

    def test_empty_graph_no_cycles(self):
        assert detect_cycles([]) == []

    def test_cycle_path_is_agent_id_list(self):
        edges = [("planner", "executor"), ("executor", "planner")]
        cycles = detect_cycles(edges)
        assert isinstance(cycles[0], list)
        assert all(isinstance(n, str) for n in cycles[0])
```

- [ ] **Step 2: Run — expect FAIL**

```bash
cd analyzer && pytest tests/test_dfs.py -v
```

- [ ] **Step 3: Implement `algorithms/dfs.py`**

```python
# analyzer/algorithms/dfs.py
from collections import defaultdict
from typing import List, Tuple

def detect_cycles(edges: List[Tuple[str, str]]) -> List[List[str]]:
    """
    DFS cycle detection on directed graph.
    Returns list of cycle paths (each path is a list of agent_ids).
    Complexity: O(V+E) per call.
    """
    graph: dict[str, list[str]] = defaultdict(list)
    for src, dst in edges:
        graph[src].append(dst)

    visited: set[str] = set()
    rec_stack: set[str] = set()
    cycles: list[list[str]] = []
    path: list[str] = []

    def dfs(node: str) -> None:
        visited.add(node)
        rec_stack.add(node)
        path.append(node)
        for neighbor in graph[node]:
            if neighbor not in visited:
                dfs(neighbor)
            elif neighbor in rec_stack:
                # Extract cycle from path
                cycle_start = path.index(neighbor)
                cycles.append(path[cycle_start:] + [neighbor])
        path.pop()
        rec_stack.discard(node)

    for node in set(n for edge in edges for n in edge):
        if node not in visited:
            dfs(node)

    return cycles
```

- [ ] **Step 4: Run DFS tests — expect PASS**

- [ ] **Step 5: Write and implement SHA-256 stall detection**

`analyzer/tests/test_sha256.py`:

```python
from analyzer.algorithms.sha256 import compute_state_hash, detect_stall

def test_same_state_produces_same_hash():
    state = {"agent_id": "planner", "op": "llm_call", "output": "do this"}
    h1 = compute_state_hash(state)
    h2 = compute_state_hash(state)
    assert h1 == h2

def test_different_state_produces_different_hash():
    s1 = {"agent_id": "a", "op": "llm_call", "output": "result A"}
    s2 = {"agent_id": "a", "op": "llm_call", "output": "result B"}
    assert compute_state_hash(s1) != compute_state_hash(s2)

def test_stall_detected_after_three_repeated_hashes():
    hashes = ["abc123", "abc123", "abc123"]
    assert detect_stall(hashes, threshold=3) is True

def test_no_stall_with_unique_hashes():
    hashes = ["abc", "def", "ghi"]
    assert detect_stall(hashes, threshold=3) is False
```

`analyzer/algorithms/sha256.py`:

```python
import hashlib, json
from typing import Any

def compute_state_hash(state: dict[str, Any]) -> str:
    """SHA-256 hash of agent_id + operation_type + output_payload."""
    canonical = json.dumps({
        "agent_id": state.get("agent_id", ""),
        "op": state.get("op", ""),
        "output": state.get("output", ""),
    }, sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()

def detect_stall(recent_hashes: list[str], threshold: int = 3) -> bool:
    """Returns True if the last N hashes are all identical."""
    if len(recent_hashes) < threshold:
        return False
    return len(set(recent_hashes[-threshold:])) == 1
```

- [ ] **Step 6: Write and implement BFS cascading failure attribution**

`analyzer/tests/test_bfs.py`:

```python
from analyzer.algorithms.bfs import find_cascade_root

def test_direct_failure_returns_self():
    # Agent A fails, no predecessors → root is A
    edges = [("a", "b"), ("b", "c")]
    failed_agent = "a"
    root = find_cascade_root(edges, failed_agent)
    assert root == "a"

def test_cascade_traces_back_to_originator():
    # A → B → C; C fails; cascade root should trace to A
    edges = [("a", "b"), ("b", "c")]
    root, path = find_cascade_root(edges, "c", return_path=True)
    assert root == "a"
    assert path == ["a", "b", "c"]

def test_no_predecessors_for_isolated_node():
    root = find_cascade_root([("x", "y")], "z")
    assert root == "z"
```

`analyzer/algorithms/bfs.py`:

```python
from collections import defaultdict, deque
from typing import Optional

def find_cascade_root(
    edges: list[tuple[str, str]],
    failed_agent: str,
    return_path: bool = False,
) -> str | tuple[str, list[str]]:
    """
    BFS backward from failed_agent to find the cascade originator.
    Returns the agent with no predecessors in the error path.
    """
    predecessors: dict[str, list[str]] = defaultdict(list)
    for src, dst in edges:
        predecessors[dst].append(src)

    visited = set()
    queue = deque([(failed_agent, [failed_agent])])
    best_root = failed_agent
    best_path = [failed_agent]

    while queue:
        node, path = queue.popleft()
        if node in visited:
            continue
        visited.add(node)
        preds = predecessors.get(node, [])
        if not preds:
            best_root, best_path = node, path
        for pred in preds:
            if pred not in visited:
                queue.append((pred, [pred] + path))

    if return_path:
        return best_root, best_path
    return best_root
```

- [ ] **Step 7: Write and implement Session FSM**

`analyzer/algorithms/fsm.py`:

```python
from enum import Enum

class SessionState(str, Enum):
    ACTIVE = "active"
    DEGRADING = "degrading"
    STALLED = "stalled"
    RECOVERING = "recovering"
    TERMINATED = "terminated"

class SessionFSM:
    """
    State machine tracking session-level health.
    Transitions triggered by CUSUM-based signal changes.
    """
    def __init__(self):
        self._state = SessionState.ACTIVE

    @property
    def state(self) -> SessionState:
        return self._state

    def on_quality_drop(self) -> None:
        if self._state == SessionState.ACTIVE:
            self._state = SessionState.DEGRADING
        elif self._state == SessionState.RECOVERING:
            self._state = SessionState.DEGRADING

    def on_stall_detected(self) -> None:
        self._state = SessionState.STALLED

    def on_quality_recover(self) -> None:
        if self._state in (SessionState.DEGRADING, SessionState.STALLED):
            self._state = SessionState.RECOVERING

    def on_session_end(self) -> None:
        self._state = SessionState.TERMINATED
```

`analyzer/tests/test_fsm.py`:

```python
from analyzer.algorithms.fsm import SessionFSM, SessionState

def test_initial_state_is_active():
    fsm = SessionFSM()
    assert fsm.state == SessionState.ACTIVE

def test_quality_drop_transitions_to_degrading():
    fsm = SessionFSM()
    fsm.on_quality_drop()
    assert fsm.state == SessionState.DEGRADING

def test_stall_from_degrading():
    fsm = SessionFSM()
    fsm.on_quality_drop()
    fsm.on_stall_detected()
    assert fsm.state == SessionState.STALLED

def test_recovery_path():
    fsm = SessionFSM()
    fsm.on_quality_drop()
    fsm.on_quality_recover()
    assert fsm.state == SessionState.RECOVERING
```

- [ ] **Step 8: Implement `graph.py`** — in-memory AgentGraph builder that ties together all four algorithms.

- [ ] **Step 9: Implement `storage.py`** — writes `AgentGraph` snapshots and `WorkflowTrace` to TimescaleDB.

- [ ] **Step 10: Implement `main.py`** — consume TWO Redis streams:

```python
# analyzer/main.py — subscribe to BOTH streams per ARCHITECTURE.md §3.6
#
# pt:stream:spans  — raw span batches from collector
# pt:stream:events — agent lifecycle events (start, stop, handoff, etc.)
#
# For each span: build graph, run DFS/SHA-256/BFS, update session FSM
# For each event: update AgentEvent table, emit handoff edges to graph
#
# pt:stream:events message shape (from ARCHITECTURE.md §5.2 implicit contract):
# {"event_id": "uuid", "span_id": "uuid", "trace_id": "uuid",
#  "session_id": "uuid", "agent_id": "str", "event_type": "start|stop|handoff|...",
#  "timestamp": "ISO-8601", "payload": {}, "target_agent_id": "str|null"}

import asyncio
import redis.asyncio as redis
import os

REDIS_URL = os.getenv("PULSETRACE_REDIS_URL", "redis://redis:6379/0")

async def consume_spans(r: redis.Redis, graph_builder) -> None:
    last_id = "$"
    while True:
        results = await r.xread({"pt:stream:spans": last_id}, count=100, block=100)
        for _, messages in results:
            for msg_id, data in messages:
                last_id = msg_id
                await graph_builder.process_span(data)

async def consume_events(r: redis.Redis, graph_builder) -> None:
    last_id = "$"
    while True:
        results = await r.xread({"pt:stream:events": last_id}, count=100, block=100)
        for _, messages in results:
            for msg_id, data in messages:
                last_id = msg_id
                await graph_builder.process_event(data)

async def main():
    r = redis.from_url(REDIS_URL, decode_responses=True)
    from analyzer.graph import GraphBuilder
    gb = GraphBuilder()
    await asyncio.gather(consume_spans(r, gb), consume_events(r, gb))

if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 11b: Wire `pt:stream:events` in the Collector**

The Collector must fan out lifecycle events to `pt:stream:events`. Add this to the Go collector's `internal/publisher/redis.go`:

```go
// When a span has operation_type in ["start", "stop", "handoff", "tool_invoke",
// "message_send", "message_receive", "state_update", "error"], also publish
// an AgentEvent to pt:stream:events.
func (p *RedisPublisher) publishEvent(ctx context.Context, span *plugin.Span) error {
    eventTypes := map[string]bool{
        "llm_call": false, "tool_call": true, "handoff": true,
        "message_send": true, "message_receive": true,
        "state_update": true, "decision": false,
    }
    if !eventTypes[span.Attributes["operation_type"]] {
        return nil
    }
    event := map[string]interface{}{
        "event_id":        uuid.New().String(),
        "span_id":         span.SpanID,
        "trace_id":        span.TraceID,
        "session_id":      span.Attributes["pt.session.id"],
        "agent_id":        span.Attributes["pt.agent.id"],
        "event_type":      span.Attributes["operation_type"],
        "timestamp":       time.Now().UTC().Format(time.RFC3339Nano),
        "payload":         "{}",
        "target_agent_id": span.Attributes["pt.handoff.target"],
    }
    data, _ := json.Marshal(event)
    return p.client.XAdd(ctx, &redis.XAddArgs{
        Stream: "pt:stream:events",
        Values: map[string]interface{}{"data": string(data)},
        MaxLen: 100_000,
        Approx: true,
    }).Err()
}
```

- [ ] **Step 11c: Write test for `pt:stream:events` fan-out**

`collector/go/tests/events_test.go`:

```go
func TestHandoffSpanPublishedToEventsStream(t *testing.T) {
    // Set up mock Redis; inject a handoff span; verify XAdd called on pt:stream:events
    mockRedis := newMockRedis()
    pub := publisher.NewRedisPublisher(mockRedis)
    span := &plugin.Span{
        TraceID: "trace1", SpanID: "span1",
        Attributes: map[string]interface{}{
            "operation_type":   "handoff",
            "pt.agent.id":      "planner",
            "pt.handoff.target": "executor",
            "pt.session.id":    "session1",
        },
    }
    pub.Publish(context.Background(), []*plugin.Span{span})
    if mockRedis.XAddCount("pt:stream:events") == 0 {
        t.Error("expected handoff span to be published to pt:stream:events")
    }
    if mockRedis.XAddCount("pt:stream:spans") == 0 {
        t.Error("expected span to also be published to pt:stream:spans")
    }
}
```

The Analyzer's `consume_events()` coroutine (Step 10) then consumes this stream and writes `AgentEvent` rows to TimescaleDB.

- [ ] **Step 11: Run all tests**

```bash
cd analyzer && pytest tests/ -v --tb=short
```

- [ ] **Step 12: Write integration test** — spin up Redis + TimescaleDB (Docker), publish 10 spans including a cycle, verify alert published to `pt:stream:alerts` and graph written to DB.

- [ ] **Step 13: Commit**

```bash
git add analyzer/
git commit -m "feat(analyzer): agent graph analyzer with DFS, SHA-256, BFS, session FSM"
```

---

### Task 1.8: Evaluation Engine — Tier 1

> Prerequisite: Task 1.10 (storage) complete.

**Files:**
- Create: `eval/tier1/schema_validator.py`
- Create: `eval/tier1/token_stats.py`
- Create: `eval/tier1/sha256_stall.py`
- Create: `eval/tier1/isolation_forest.py`
- Create: `eval/tests/test_tier1.py`
- Create: `eval/pipeline.py`
- Create: `eval/main.py`

- [ ] **Step 1: Write failing Tier 1 tests**

`eval/tests/test_tier1.py`:

```python
import pytest
from uuid import uuid4
from datetime import datetime, timezone
from pulsetrace_core.models import Span, EvaluationResult

def make_span(**kwargs) -> Span:
    defaults = dict(
        span_id=uuid4(), trace_id=uuid4(), session_id=uuid4(),
        agent_id="a", agent_name="A", framework="langgraph",
        operation_type="llm_call", start_time=datetime.now(tz=timezone.utc)
    )
    defaults.update(kwargs)
    return Span(**defaults)


class TestSchemaValidator:
    def test_valid_span_passes(self):
        from eval.tier1.schema_validator import SchemaValidator
        span = make_span()
        result = SchemaValidator().evaluate(span)
        assert result.verdict == "pass"
        assert result.tier_used == 1
        assert result.llm_call_made is False

    def test_error_span_produces_warn(self):
        from eval.tier1.schema_validator import SchemaValidator
        span = make_span(status="error", error_message="Timeout")
        result = SchemaValidator().evaluate(span)
        assert result.verdict in ("warn", "fail")


class TestTokenStatsEvaluator:
    def test_normal_tokens_pass(self):
        from eval.tier1.token_stats import TokenStatsEvaluator
        evaluator = TokenStatsEvaluator()
        # Establish baseline with 10 normal spans
        for _ in range(10):
            evaluator.update("agent-1", input_tokens=100, output_tokens=50)
        result = evaluator.evaluate(make_span(
            agent_id="agent-1", input_tokens=105, output_tokens=48
        ))
        assert result.verdict == "pass"

    def test_anomalous_tokens_trigger_warn(self):
        from eval.tier1.token_stats import TokenStatsEvaluator
        evaluator = TokenStatsEvaluator()
        for _ in range(20):
            evaluator.update("agent-1", input_tokens=100, output_tokens=50)
        # 10x normal → Z-score >> 3.0
        result = evaluator.evaluate(make_span(
            agent_id="agent-1", input_tokens=10000, output_tokens=5000
        ))
        assert result.verdict in ("warn", "fail")


class TestIsolationForest:
    def test_normal_trace_passes(self):
        from eval.tier1.isolation_forest import IsolationForestEvaluator
        evaluator = IsolationForestEvaluator()
        for i in range(50):
            evaluator.fit_one({"cost": 0.01, "tokens": 100, "duration": 200})
        result = evaluator.evaluate(make_span(cost_usd=0.01, input_tokens=100))
        assert result.verdict in ("pass", "warn")

    def test_outlier_trace_flagged(self):
        from eval.tier1.isolation_forest import IsolationForestEvaluator
        evaluator = IsolationForestEvaluator()
        for i in range(50):
            evaluator.fit_one({"cost": 0.01, "tokens": 100, "duration": 200})
        result = evaluator.evaluate(make_span(cost_usd=100.0, input_tokens=100000))
        assert result.verdict in ("warn", "fail")
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `tier1/schema_validator.py`**

```python
# eval/tier1/schema_validator.py
from uuid import uuid4
from datetime import datetime, timezone
from pulsetrace_core.models import Span, EvaluationResult

class SchemaValidator:
    """Tier 1: Pydantic schema validation on output_payload."""
    def evaluate(self, span: Span) -> EvaluationResult:
        verdict = "fail" if span.status == "error" else "pass"
        score = 0.0 if span.status == "error" else 1.0
        if span.status == "error" and span.error_message:
            verdict = "warn"
            score = 0.3
        return EvaluationResult(
            result_id=uuid4(),
            span_id=span.span_id,
            trace_id=span.trace_id,
            evaluation_type="quality_regression",
            tier_used=1,
            score=score,
            confidence=1.0,
            verdict=verdict,
            latency_ms=0.0,
            timestamp=datetime.now(tz=timezone.utc),
            llm_call_made=False,
        )
```

- [ ] **Step 4: Implement `tier1/token_stats.py`** — rolling Z-score + CUSUM per agent

```python
# eval/tier1/token_stats.py
import math
from collections import defaultdict
from uuid import uuid4
from datetime import datetime, timezone
from pulsetrace_core.models import Span, EvaluationResult

class TokenStatsEvaluator:
    def __init__(self, z_threshold: float = 3.0):
        self._z_threshold = z_threshold
        self._counts: dict[str, list[int]] = defaultdict(list)

    def update(self, agent_id: str, input_tokens: int, output_tokens: int) -> None:
        self._counts[agent_id].append(input_tokens + output_tokens)

    def evaluate(self, span: Span) -> EvaluationResult:
        if span.input_tokens is None and span.output_tokens is None:
            return self._pass(span)
        total = (span.input_tokens or 0) + (span.output_tokens or 0)
        self.update(span.agent_id, span.input_tokens or 0, span.output_tokens or 0)
        history = self._counts[span.agent_id]
        if len(history) < 5:
            return self._pass(span)
        mean = sum(history) / len(history)
        variance = sum((x - mean) ** 2 for x in history) / len(history)
        stdev = math.sqrt(variance) if variance > 0 else 1
        z = abs((total - mean) / stdev)
        if z > self._z_threshold:
            return self._warn(span, z)
        return self._pass(span)

    def _pass(self, span: Span) -> EvaluationResult:
        return EvaluationResult(
            result_id=uuid4(), span_id=span.span_id, trace_id=span.trace_id,
            evaluation_type="cost_anomaly", tier_used=1,
            score=1.0, confidence=1.0, verdict="pass",
            latency_ms=0.0, timestamp=datetime.now(tz=timezone.utc),
        )

    def _warn(self, span: Span, z_score: float) -> EvaluationResult:
        return EvaluationResult(
            result_id=uuid4(), span_id=span.span_id, trace_id=span.trace_id,
            evaluation_type="cost_anomaly", tier_used=1,
            score=min(1.0, z_score / 10),
            confidence=0.9, verdict="warn",
            details={"z_score": z_score},
            latency_ms=0.0, timestamp=datetime.now(tz=timezone.utc),
        )
```

- [ ] **Step 5: Implement `tier1/isolation_forest.py`** — scikit-learn `IsolationForest` on session feature vectors (cost_usd, input_tokens, output_tokens, duration_ms).

- [ ] **Step 6: Implement `pipeline.py`** — Tier orchestrator; runs Tier 1 always, escalates to Tier 2 when inconclusive.

- [ ] **Step 7: Run all Tier 1 tests**

```bash
cd eval && pytest tests/test_tier1.py -v --tb=short
```

Expected: All pass.

- [ ] **Step 8: Commit**

```bash
git add eval/tier1/ eval/pipeline.py
git commit -m "feat(eval): Tier 1 evaluation engine — schema, token Z-score, CUSUM, isolation forest"
```

---

### Task 1.9: Evaluation Engine — Tier 2

> Prerequisite: Task 0.5 (model benchmarks) complete (model selection confirmed). Task 1.8 complete.

**Files:**
- Create: `eval/tier2/model_loader.py`
- Create: `eval/tier2/loop_convergence.py`
- Create: `eval/tier2/drift.py`
- Modify: `eval/pipeline.py`
- Modify: `eval/Dockerfile`
- Create: `eval/tests/test_tier2.py`

- [ ] **Step 1: Write failing Tier 2 tests**

`eval/tests/test_tier2.py`:

```python
import pytest
import numpy as np

class TestLoopConvergenceDetector:
    def test_semantically_similar_outputs_flagged(self):
        from eval.tier2.loop_convergence import LoopConvergenceDetector
        detector = LoopConvergenceDetector(similarity_threshold=0.95, window=3)
        # Add 3 near-identical outputs
        for _ in range(3):
            result = detector.check(
                agent_id="planner",
                output="The plan is to execute step A then step B.",
                span_id=None, trace_id=None
            )
        assert result is not None
        assert result.verdict in ("warn", "fail")
        assert result.tier_used == 2
        assert result.llm_call_made is False

    def test_diverse_outputs_not_flagged(self):
        from eval.tier2.loop_convergence import LoopConvergenceDetector
        detector = LoopConvergenceDetector(similarity_threshold=0.95, window=3)
        outputs = [
            "Step A: analyze requirements",
            "Step B: design the solution architecture",
            "Step C: implement the database schema",
        ]
        result = None
        for out in outputs:
            result = detector.check(agent_id="planner", output=out,
                                    span_id=None, trace_id=None)
        assert result is None or result.verdict == "pass"

    def test_latency_under_15ms(self):
        from eval.tier2.loop_convergence import LoopConvergenceDetector
        import time
        detector = LoopConvergenceDetector()
        t0 = time.perf_counter()
        for _ in range(100):
            detector.check("a", "some output text here", None, None)
        elapsed = (time.perf_counter() - t0) * 1000 / 100
        assert elapsed < 15.0, f"P99 latency {elapsed:.1f}ms exceeds 15ms SLO"
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `tier2/model_loader.py`** — loads `all-MiniLM-L6-v2` always; loads `all-mpnet-base-v2` if `PULSETRACE_EVAL_TIER_MAX >= 2`. Warms up models at service start.

```python
# eval/tier2/model_loader.py
import os
from sentence_transformers import SentenceTransformer

_models: dict[str, SentenceTransformer] = {}

def load_models() -> None:
    tier_max = int(os.getenv("PULSETRACE_EVAL_TIER_MAX", "2"))
    if tier_max >= 2:
        _models["minilm"] = SentenceTransformer("all-MiniLM-L6-v2")
        _models["mpnet"] = SentenceTransformer("all-mpnet-base-v2")
    print(f"[eval/tier2] Models loaded: {list(_models.keys())}")

def get_model(name: str) -> SentenceTransformer:
    if name not in _models:
        raise RuntimeError(f"Model '{name}' not loaded. Call load_models() first.")
    return _models[name]
```

- [ ] **Step 4: Implement `tier2/loop_convergence.py`**

```python
# eval/tier2/loop_convergence.py
import os
import numpy as np
from uuid import uuid4, UUID
from datetime import datetime, timezone
from collections import defaultdict
from typing import Optional
from pulsetrace_core.models import EvaluationResult

class LoopConvergenceDetector:
    def __init__(self, similarity_threshold: float = 0.95, window: int = 3):
        self._threshold = similarity_threshold
        self._window = window
        self._buffers: dict[str, list[np.ndarray]] = defaultdict(list)
        tier_max = int(os.getenv("PULSETRACE_EVAL_TIER_MAX", "2"))
        if tier_max >= 2:
            from .model_loader import get_model
            self._model = get_model("minilm")
        else:
            self._model = None

    def check(
        self,
        agent_id: str,
        output: str,
        span_id: Optional[UUID],
        trace_id: Optional[UUID],
    ) -> Optional[EvaluationResult]:
        if self._model is None:
            return None

        embedding = self._model.encode([output])[0]
        buf = self._buffers[agent_id]
        buf.append(embedding)
        if len(buf) > self._window:
            buf.pop(0)

        if len(buf) < self._window:
            return None

        # Check all pairwise cosine similarities in window
        sims = []
        for i in range(len(buf) - 1):
            cos = float(np.dot(buf[i], buf[-1]) /
                        (np.linalg.norm(buf[i]) * np.linalg.norm(buf[-1]) + 1e-8))
            sims.append(cos)

        avg_sim = float(np.mean(sims))
        if avg_sim >= self._threshold:
            return EvaluationResult(
                result_id=uuid4(),
                span_id=span_id or uuid4(),
                trace_id=trace_id or uuid4(),
                evaluation_type="loop_convergence",
                tier_used=2,
                score=avg_sim,
                confidence=0.85,
                verdict="warn" if avg_sim < 0.98 else "fail",
                details={"avg_similarity": avg_sim, "window": self._window},
                model_used="all-MiniLM-L6-v2",
                latency_ms=0.0,
                timestamp=datetime.now(tz=timezone.utc),
                llm_call_made=False,
            )
        return None
```

- [ ] **Step 5: Implement `tier2/drift.py`** — mpnet-based embedding drift over session using CUSUM.

- [ ] **Step 6: Update `eval/pipeline.py`** — add Tier 2 escalation: only invoke Tier 2 when Tier 1 returns `verdict="unknown"` or confidence < 0.8.

- [ ] **Step 7: Add `PULSETRACE_EVAL_TIER_MAX=1` guard** — if `TIER_MAX=1`, skip Tier 2 entirely.

- [ ] **Step 8: Run all tests**

```bash
cd eval && pytest tests/ -v --tb=short
```

- [ ] **Step 9: Run latency check** — verify < 15ms P99 on 4-core CPU.

- [ ] **Step 10: Commit**

```bash
git add eval/tier2/ eval/pipeline.py
git commit -m "feat(eval): Tier 2 evaluation engine — MiniLM loop convergence + mpnet drift detection"
```

---

### Task 1.9b: Evaluation Engine — Tier 4 LLM Fallback (Scaffolding)

> Infrastructure only in Phase 1. Full release in Phase 2 (Task 2.6). No marketing mention.

**Files:**
- Create: `eval/tier4/llm_fallback.py`
- Modify: `eval/pipeline.py`

- [ ] **Step 1: Write test — Tier 4 disabled by default**

```python
# eval/tests/test_tier4.py
import os
import pytest

def test_tier4_disabled_when_no_key_set():
    """When PULSETRACE_EVAL_LLM_FALLBACK_KEY is unset, Tier 4 never fires."""
    os.environ.pop("PULSETRACE_EVAL_LLM_FALLBACK_KEY", None)
    from eval.tier4.llm_fallback import LLMFallbackDispatcher
    dispatcher = LLMFallbackDispatcher()
    assert dispatcher.is_enabled() is False

def test_tier4_enabled_when_key_present(monkeypatch):
    monkeypatch.setenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "sk-test-123")
    from eval.tier4.llm_fallback import LLMFallbackDispatcher
    dispatcher = LLMFallbackDispatcher()
    assert dispatcher.is_enabled() is True

def test_tier4_task_whitelist():
    from eval.tier4.llm_fallback import TIER4_TASK_WHITELIST
    assert "open_ended_quality" in TIER4_TASK_WHITELIST
    assert "rubric_scoring" in TIER4_TASK_WHITELIST
    assert "mathematical_facts" in TIER4_TASK_WHITELIST
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `tier4/llm_fallback.py`**

> **Schema decision for Tier 4 results:** `EvaluationResult.tier_used` is `Literal[1, 2, 3]` in ARCHITECTURE.md §4. The correct fix is to update the model to `Literal[1, 2, 3, 4]` — add this to `models.py` and the DDL `CHECK` constraint before any Tier 4 code ships. Also update the `evaluation_results` table DDL:
>
> ```sql
> -- infra/db/migrations/002_tier4_support.sql
> ALTER TABLE evaluation_results DROP CONSTRAINT evaluation_results_tier_used_check;
> ALTER TABLE evaluation_results ADD CONSTRAINT evaluation_results_tier_used_check
>   CHECK (tier_used IN (1, 2, 3, 4));
> ```
>
> And in `models.py`:
> ```python
> tier_used: Literal[1, 2, 3, 4]  # 4 = LLM fallback invoked
> ```
>
> `llm_call_made=True` continues to serve as the non-nullable audit field. `tier_used=4` is the semantic signal. These two fields together provide a complete audit trail. Apply this migration before implementing Tier 4 dispatch in Task 2.6.

```python
# eval/tier4/llm_fallback.py
import os
from typing import Optional

TIER4_TASK_WHITELIST = frozenset([
    "open_ended_quality",
    "rubric_scoring",
    "mathematical_facts",
    "complex_reasoning",
])

class LLMFallbackDispatcher:
    """
    Tier 4 LLM fallback — opt-in only.
    Requires PULSETRACE_EVAL_LLM_FALLBACK_KEY to be set.
    Only fires for tasks in TIER4_TASK_WHITELIST.
    Results are written with tier_used=3 and llm_call_made=True to remain schema-valid.
    Phase 1: scaffolding only. Full release in Phase 2.
    """
    def __init__(self):
        self._api_key = os.getenv("PULSETRACE_EVAL_LLM_FALLBACK_KEY", "")
        self._tier_max = int(os.getenv("PULSETRACE_EVAL_TIER_MAX", "2"))

    def is_enabled(self) -> bool:
        return bool(self._api_key) and self._tier_max >= 4

    def dispatch(self, task_type: str, context: dict) -> Optional[dict]:
        if not self.is_enabled():
            return None
        if task_type not in TIER4_TASK_WHITELIST:
            return None
        # Phase 1: scaffolding — actual LLM call implemented in Phase 2
        raise NotImplementedError("Tier 4 full implementation ships in Phase 2")
```

- [ ] **Step 4: Run tests**

```bash
cd eval && pytest tests/test_tier4.py -v
```

- [ ] **Step 5: Commit**

```bash
git add eval/tier4/
git commit -m "feat(eval): Tier 4 LLM fallback scaffolding — disabled by default, whitelist defined"
```

---

## Chunk 5: Phase 1 — API + Dashboard (Tasks 1.11–1.14)

---

### Task 1.11: FastAPI Server

> Prerequisite: Tasks 1.7, 1.8, 1.9, 1.10 complete.

**Files:**
- Create: `api/main.py`
- Create: `api/middleware.py`
- Create: `api/routers/health.py`
- Create: `api/routers/traces.py`
- Create: `api/routers/sessions.py`
- Create: `api/routers/agents.py`
- Create: `api/routers/evaluations.py`
- Create: `api/routers/alerts.py`
- Create: `api/websockets/handlers.py`
- Create: `api/Dockerfile`
- Create: `api/tests/test_traces.py`
- Create: `api/tests/conftest.py`

- [ ] **Step 1: Write failing tests for REST endpoints**

`api/tests/conftest.py`:

```python
import pytest
import asyncio
from httpx import AsyncClient, ASGITransport
from api.main import create_app

@pytest.fixture
async def client():
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test"
    ) as c:
        yield c
```

`api/tests/test_traces.py`:

```python
import pytest
from uuid import uuid4

class TestHealthEndpoints:
    @pytest.mark.asyncio
    async def test_health_returns_200(self, client):
        resp = await client.get("/api/v1/health")
        assert resp.status_code == 200
        data = resp.json()
        assert "status" in data

    @pytest.mark.asyncio
    async def test_status_returns_eval_info(self, client):
        resp = await client.get("/api/v1/status")
        assert resp.status_code == 200
        data = resp.json()
        assert "eval_tier_max" in data

class TestTraceEndpoints:
    @pytest.mark.asyncio
    async def test_list_traces_returns_paginated(self, client):
        resp = await client.get("/api/v1/traces?limit=10&offset=0")
        assert resp.status_code == 200
        data = resp.json()
        assert "items" in data
        assert "total" in data

    @pytest.mark.asyncio
    async def test_get_trace_not_found(self, client):
        resp = await client.get(f"/api/v1/traces/{uuid4()}")
        assert resp.status_code == 404

class TestIngest:
    @pytest.mark.asyncio
    async def test_bulk_span_ingest(self, client):
        """HTTP SDK fallback ingest endpoint."""
        spans = [{
            "span_id": str(uuid4()),
            "trace_id": str(uuid4()),
            "session_id": str(uuid4()),
            "agent_id": "test-agent",
            "agent_name": "TestAgent",
            "framework": "custom",
            "operation_type": "llm_call",
            "start_time": "2026-01-01T00:00:00Z",
        }]
        resp = await client.post("/api/v1/ingest/spans", json={"spans": spans})
        assert resp.status_code == 202
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `api/main.py`**

```python
# api/main.py
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .routers import health, traces, sessions, agents, evaluations, alerts
from .middleware import APIKeyMiddleware

def create_app() -> FastAPI:
    app = FastAPI(title="PulseTrace API", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=["*"],
                       allow_methods=["*"], allow_headers=["*"])
    if os.getenv("PULSETRACE_API_KEY"):
        app.add_middleware(APIKeyMiddleware)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(traces.router, prefix="/api/v1")
    app.include_router(sessions.router, prefix="/api/v1")
    app.include_router(agents.router, prefix="/api/v1")
    app.include_router(evaluations.router, prefix="/api/v1")
    app.include_router(alerts.router, prefix="/api/v1")
    return app

app = create_app()
```

- [ ] **Step 4: Implement all routers** — each router exposes exactly the endpoints listed in `ARCHITECTURE.md §6.1`. Use async SQLAlchemy with `get_db()` dependency. Add pagination (`limit`, `offset`) to all list endpoints.

Key endpoint signatures:
```python
# traces.py
@router.get("/traces", response_model=PaginatedResponse[WorkflowTrace])
@router.get("/traces/{trace_id}", response_model=WorkflowTrace)
@router.get("/traces/{trace_id}/spans", response_model=list[Span])
@router.get("/traces/{trace_id}/graph", response_model=AgentGraph)
@router.get("/traces/{trace_id}/evaluations", response_model=list[EvaluationResult])
@router.post("/ingest/spans", status_code=202)
```

- [ ] **Step 5: Implement WebSocket handlers**

`api/websockets/handlers.py`:

```python
# Bridges Redis Streams → WebSocket clients
# Four WS endpoints from ARCHITECTURE.md §6.2:
# WS /ws/traces         → pt:stream:spans
# WS /ws/graph/{sid}   → pt:graph:{session_id} (Redis key poll + alerts)
# WS /ws/alerts        → pt:stream:alerts
# WS /ws/evaluations   → pt:stream:eval_results

from fastapi import WebSocket, WebSocketDisconnect
import asyncio
import redis.asyncio as redis

async def stream_bridge(ws: WebSocket, redis_client, stream_key: str):
    await ws.accept()
    last_id = "$"
    try:
        while True:
            results = await redis_client.xread(
                {stream_key: last_id}, count=10, block=100
            )
            for _, messages in results:
                for msg_id, data in messages:
                    last_id = msg_id
                    await ws.send_json(data)
    except WebSocketDisconnect:
        pass
```

- [ ] **Step 6: Implement `api/middleware.py`** — optional API key auth + request logging.

- [ ] **Step 7: Run all API tests**

```bash
cd api && pytest tests/ -v --asyncio-mode=auto --tb=short
```

- [ ] **Step 8: Write `Dockerfile`**

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY . .
RUN pip install -e .
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 9: Add to Docker Compose** under `api` service with `depends_on: [timescaledb, redis]`.

- [ ] **Step 10: Commit**

```bash
git add api/
git commit -m "feat(api): FastAPI server — all REST + WebSocket endpoints"
```

---

### Task 1.12: React + TypeScript Dashboard

> Prerequisite: Task 1.11 complete (API endpoints available).

**Files:**
- Create: `dashboard/package.json`
- Create: `dashboard/vite.config.ts`
- Create: `dashboard/src/api/client.ts`
- Create: `dashboard/src/api/websocket.ts`
- Create: `dashboard/src/plugins/registry.ts`
- Create: `dashboard/src/views/AgentGraph.tsx`
- Create: `dashboard/src/views/TraceTimeline.tsx`
- Create: `dashboard/src/views/FailureAnalysis.tsx`
- Create: `dashboard/src/views/LoopAlerts.tsx`
- Create: `dashboard/src/views/CostAttribution.tsx`
- Create: `dashboard/src/views/SessionAnalytics.tsx`
- Create: `dashboard/src/App.tsx`
- Create: `dashboard/Dockerfile`
- Create: `dashboard/tests/AgentGraph.test.tsx`

- [ ] **Step 1: Initialize Vite + React + TypeScript project**

```bash
cd dashboard
npm create vite@latest . -- --template react-ts
npm install @tanstack/react-query zustand reactflow recharts tailwindcss \
  @tailwindcss/vite axios vitest @testing-library/react @testing-library/jest-dom
npx tailwindcss init -p
```

- [ ] **Step 2: Write failing component tests**

`dashboard/tests/AgentGraph.test.tsx`:

```tsx
import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { AgentGraph } from "../src/views/AgentGraph";

vi.mock("reactflow", () => ({
  ReactFlow: ({ nodes }: { nodes: any[] }) => (
    <div data-testid="react-flow">
      {nodes.map((n) => (
        <div key={n.id} data-testid={`node-${n.id}`}>
          {n.data.label}
        </div>
      ))}
    </div>
  ),
  Background: () => null,
  Controls: () => null,
}));

describe("AgentGraph", () => {
  it("renders agent nodes", () => {
    const graph = {
      nodes: [
        { agent_id: "planner", agent_name: "PlannerAgent",
          framework: "langgraph", total_cost_usd: 0.05,
          span_count: 10, evaluation_scores: {} },
      ],
      edges: [],
      has_cycle: false,
      cycle_paths: [],
    };
    render(<AgentGraph graph={graph} />);
    expect(screen.getByTestId("react-flow")).toBeInTheDocument();
    expect(screen.getByTestId("node-planner")).toBeInTheDocument();
  });

  it("shows cycle warning badge when cycle detected", () => {
    const graph = {
      nodes: [
        { agent_id: "a", agent_name: "AgentA", framework: "langgraph",
          total_cost_usd: 0.01, span_count: 5, evaluation_scores: {} },
      ],
      edges: [],
      has_cycle: true,
      cycle_paths: [["a", "b", "a"]],
    };
    render(<AgentGraph graph={graph} />);
    expect(screen.getByText(/cycle detected/i)).toBeInTheDocument();
  });
});
```

- [ ] **Step 3: Run — expect FAIL**

```bash
cd dashboard && npx vitest run
```

- [ ] **Step 4: Implement `src/plugins/registry.ts`**

```typescript
// dashboard/src/plugins/registry.ts
import React from "react";

export type SlotName =
  | "agent.detail.sidebar"
  | "trace.timeline.annotation"
  | "graph.node.overlay"
  | "dashboard.tab";

type SlotComponent = React.ComponentType<Record<string, unknown>>;

const registry = new Map<SlotName, SlotComponent[]>();

export function registerPlugin(slot: SlotName, component: SlotComponent): void {
  const existing = registry.get(slot) ?? [];
  registry.set(slot, [...existing, component]);
}

export function getPlugins(slot: SlotName): SlotComponent[] {
  return registry.get(slot) ?? [];
}

export function SlotRenderer({
  slot,
  props = {},
}: {
  slot: SlotName;
  props?: Record<string, unknown>;
}): React.ReactElement {
  const components = getPlugins(slot);
  return React.createElement(
    React.Fragment,
    null,
    ...components.map((C, i) => React.createElement(C, { key: i, ...props }))
  );
}
```

- [ ] **Step 5: Implement `src/api/client.ts`** — typed axios client with all API response models.

- [ ] **Step 6: Implement `src/api/websocket.ts`** — WebSocket client with automatic reconnection (exponential backoff, max 30s).

- [ ] **Step 7: Implement `src/views/AgentGraph.tsx`**

Key features:
- `reactflow` force-directed graph; nodes = agents, edges = handoffs
- Node badges: cost (USD), evaluation score color (green/yellow/red), status
- Edge labels: handoff count, edge type icon
- Live update via `WS /ws/graph/{session_id}`
- Click node → slide-out drawer with span list, cost breakdown, eval history
- Cycle warning banner when `graph.has_cycle === true`

- [ ] **Step 8: Implement all 5 remaining views** — TraceTimeline (Gantt), FailureAnalysis (cascade tree), LoopAlerts (live feed + "LLM-Free Savings" counter), CostAttribution (pie + table + trend), SessionAnalytics (CUSUM + FSM).

- [ ] **Step 9: Implement `src/App.tsx`** — tab navigation for all 6 views; register all views via Component Registry.

- [ ] **Step 10: Run all tests**

```bash
cd dashboard && npx vitest run --coverage
```

- [ ] **Step 11: Write `Dockerfile`** — multi-stage: Node build → nginx static serve.

```dockerfile
FROM node:20-alpine AS builder
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:alpine
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 3000
```

- [ ] **Step 12: Update Docker Compose** — add `dashboard` service on `:3000`.

- [ ] **Step 13: Commit**

```bash
git add dashboard/
git commit -m "feat(dashboard): React+TS dashboard — 6 views, plugin registry, live WebSocket updates"
```

---

### Task 1.13: Docker Compose Deployment

> Full integration test — all services connected.

**Files:**
- Modify: `infra/docker-compose.yml` (add all app services)
- Create: `infra/docker-compose.override.yml`
- Modify: `infra/.env.example`
- Modify: `infra/Makefile`

- [ ] **Step 1: Add all app services to `docker-compose.yml`**

```yaml
# Add to existing docker-compose.yml:
  collector:
    build: ../collector/go
    ports:
      - "4317:4317"
      - "4318:4318"
    environment:
      - PULSETRACE_REDIS_URL=redis://redis:6379/0
      - PULSETRACE_BATCH_WINDOW_MS=100
    depends_on:
      redis:
        condition: service_healthy
    networks: [pulsetrace]

  analyzer:
    build: ../analyzer
    environment:
      - PULSETRACE_DB_URL=postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace
      - PULSETRACE_REDIS_URL=redis://redis:6379/0
    depends_on:
      timescaledb:
        condition: service_healthy
      redis:
        condition: service_healthy
    networks: [pulsetrace]

  eval-engine:
    build: ../eval
    environment:
      - PULSETRACE_DB_URL=postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace
      - PULSETRACE_REDIS_URL=redis://redis:6379/0
      - PULSETRACE_EVAL_TIER_MAX=2
    depends_on:
      timescaledb:
        condition: service_healthy
      redis:
        condition: service_healthy
    networks: [pulsetrace]

  api:
    build: ../api
    ports:
      - "8000:8000"
    environment:
      - PULSETRACE_DB_URL=postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace
      - PULSETRACE_REDIS_URL=redis://redis:6379/0
    depends_on:
      timescaledb:
        condition: service_healthy
      redis:
        condition: service_healthy
    networks: [pulsetrace]

  dashboard:
    build: ../dashboard
    ports:
      - "3000:3000"
    depends_on: [api]
    networks: [pulsetrace]

  # Phase 2 opt-in: docker compose --profile tier3 up
  eval-engine-tier3:
    build:
      context: ../eval
      dockerfile: Dockerfile.tier3
    profiles: [tier3]
    environment:
      - PULSETRACE_EVAL_TIER_MAX=3
    depends_on: [redis, timescaledb]
    networks: [pulsetrace]
```

- [ ] **Step 2: Verify `docker compose up` from clean machine**

```bash
cd infra && docker compose up --build -d
sleep 30
curl http://localhost:8000/api/v1/health
curl http://localhost:3000
```

Expected: Health endpoint returns `{"status": "ok"}`. Dashboard loads in browser.

- [ ] **Step 3: Verify data persistence across restart**

```bash
# Write a span
curl -X POST http://localhost:4318/v1/traces -d '{...}'
# Restart
docker compose restart
sleep 10
# Verify span still in DB
curl http://localhost:8000/api/v1/traces
```

- [ ] **Step 4: Test `--profile slim`** (tracing only, no model containers)

```bash
docker compose --profile slim up -d
```

- [ ] **Step 5: Test `--profile tier3`** (with NLI eval container)

- [ ] **Step 6: Commit**

```bash
git add infra/docker-compose.yml infra/docker-compose.override.yml infra/.env.example
git commit -m "feat(infra): complete Docker Compose with all 7 services, tier3 and slim profiles"
```

---

### Task 1.14: MCP Client-Side Tracing

**Files:**
- Modify: `sdks/pulsetrace-core/src/pulsetrace_core/tracer.py`
- Modify: `sdks/pulsetrace-core/tests/test_tracer.py`

- [ ] **Step 1: Write failing test**

```python
def test_mcp_span_injects_traceparent():
    from pulsetrace_core.tracer import Tracer
    from pulsetrace_core.exporter import OTLPHTTPExporter
    mock_exporter = MagicMock()
    tracer = Tracer(exporter=mock_exporter)
    headers = {}
    with tracer.start_mcp_span(
        agent_id="agent-1", agent_name="Planner",
        tool_name="search_tool", outbound_headers=headers
    ) as span:
        span.input_tokens = 50

    assert "traceparent" in headers
    assert headers["traceparent"].startswith("00-")
    mock_exporter.export.assert_called_once()
    exported = mock_exporter.export.call_args[0][0]
    assert exported.operation_type == "tool_call"
    assert exported.otel_attributes.get("pt.mcp.tool_name") == "search_tool"
```

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `start_mcp_span` in `tracer.py`**

```python
@contextmanager
def start_mcp_span(
    self,
    agent_id: str,
    agent_name: str,
    tool_name: str,
    outbound_headers: dict,
    server_manifest: Optional[dict] = None,
) -> Generator[Span, None, None]:
    """
    MCP tool invocation span. Injects W3C traceparent into outbound_headers.
    Optionally validates request against server capability manifest (Tier 1 eval).
    """
    ctx = TraceContext(session_id=self._session_id)
    outbound_headers["traceparent"] = ctx.traceparent()
    with self.start_span(
        agent_id=agent_id, agent_name=agent_name,
        framework="mcp", operation_type="tool_call"
    ) as span:
        span.otel_attributes["pt.mcp.tool_name"] = tool_name
        if server_manifest:
            span.otel_attributes["pt.mcp.manifest_validated"] = True
        yield span
```

- [ ] **Step 4: Run tests**

```bash
cd sdks/pulsetrace-core && pytest tests/ -v
```

- [ ] **Step 5: Commit**

```bash
git add sdks/pulsetrace-core/
git commit -m "feat(sdk): MCP client-side tracing with W3C traceparent injection"
```

---

### Task 1.15: Documentation

- [ ] **Step 1: Update root `README.md`** with:
  - 30-word elevator pitch
  - Demo GIF or screenshot (create placeholder, fill in later)
  - `docker compose up` quickstart (3 commands)
  - LangGraph SDK quickstart (one code block)
  - Links to full documentation

- [ ] **Step 2: Write SDK quickstart guides** — one per framework in `Docs/quickstart/`

- [ ] **Step 3: Generate API reference** from FastAPI OpenAPI schema

```bash
cd api && python -c "import json; from main import app; print(json.dumps(app.openapi(), indent=2))" > ../Docs/api-reference.json
```

- [ ] **Step 4: Write deployment guide** in `Docs/deployment.md` covering all env vars from `ARCHITECTURE.md §7.2`.

- [ ] **Step 5: Publish documentation site** — GitHub Pages (push `Docs/` as docs site) or Mintlify.

- [ ] **Step 6: Commit**

```bash
git add README.md Docs/
git commit -m "docs: SDK quickstarts, API reference, deployment guide"
```

---

### Task 1.16: Content Marketing — Phase 1

> Content cadence: 2+ pieces/week, minimum 20 pieces in first 10 weeks.

- [ ] **Write: "How We Evaluate 1 Million Agent Traces for $0"** (Week 7–8)
  - Math: $10K–$50K competitor cost vs. $0 PulseTrace cost
  - Technical: three-tier eval pipeline architecture
  - Quality: within 3–8% of GPT-4 on loop convergence and cascading failure
  - Target: Hacker News front page

- [ ] **Write: "The Hidden Cost of LLM-as-Judge in Production Observability"**
  - Cost compounding, sampling trade-offs, privacy risk
  - Target: MLOps Community Slack, LinkedIn

- [ ] **Write: "Why eBPF Cannot Debug Multi-Agent Failures"** (Week 11–13)
  - Competitive positioning vs. purely eBPF-based tools

- [ ] **Submit first Show HN post** — lead with LLM-free eval + loop detection

- [ ] **Post launch announcement** to LangChain Discord, AutoGen GitHub, CrewAI Discord

- [ ] **Write 'LangGraph Observability in 5 Minutes'** — tutorial + code (Week 7, LangChain Discord, YouTube)

- [ ] **Maintain daily community presence** in LangChain Discord, CrewAI Discord, AutoGen GitHub — answer debugging questions BEFORE mentioning PulseTrace.

- [ ] **Publish weekly changelogs** on GitHub Discussions.

---

## Chunk 6: Phase 2 — Advanced Features (Months 5–10)

---

### Task 2.1: Full MCP/A2A Cross-Boundary Tracing

**Files:**
- Create: `sdks/pulsetrace-mcp-server/` (new package)
- Modify: `dashboard/src/views/AgentGraph.tsx`

- [ ] **Step 1: Write failing tests for MCP server instrumentation**

```python
# Test: traceparent extracted from inbound MCP request → child span created
# Test: tool execution spans have parent context from client
# Test: JSON Schema validation of tool request against manifest
# Test: cross-framework trace renders as unified graph
```

- [ ] **Step 2: Implement `pulsetrace-mcp-server` package**

Key components:
- `MCPServerTracer` — extracts `traceparent` from inbound headers, creates child span
- `CapabilityValidator` — validates MCP request against JSON Schema manifest → Tier 1 eval
- Outcome span emission (success/error + response schema compliance)

- [ ] **Step 3: Implement A2A delegation tracing**

Cross-framework trace context propagation via A2A protocol `x-trace-context` header.

- [ ] **Step 4: Update AgentGraph dashboard** — render cross-framework edges with framework badge on each node.

- [ ] **Step 5: Publish `pulsetrace-mcp-server` to PyPI**

- [ ] **Step 6: Commit**

```bash
git add sdks/pulsetrace-mcp-server/
git commit -m "feat(mcp): full MCP/A2A server-side instrumentation with cross-framework trace rendering"
```

---

### Task 2.2: Enhanced Cost Attribution

- [ ] **Implement multi-provider pricing table** (OpenAI, Anthropic, Google, Mistral, etc.) in `eval/tier1/token_stats.py` or a new `api/pricing.py` module.

- [ ] **Implement per-step cost attribution** — currently only per-trace; add per-span cost breakdown.

- [ ] **Implement routing recommendation engine** — per-agent quality/cost signals → suggest lower-cost model when quality signal acceptable.

- [ ] **Implement pre-execution cost prediction** — historical trajectory clustering + goal embedding similarity.

- [ ] **Add `cost_overrun` circuit breaker trigger** integration.

- [ ] **Update Cost Attribution dashboard view** — add routing recommendations widget.

- [ ] **Commit**

```bash
git commit -m "feat(cost): enhanced attribution — per-step, routing recs, cost prediction"
```

---

### Task 2.3: Circuit Breaker API

**Files:**
- Create: `api/routers/circuit_breakers.py`
- Create: `eval/circuit_breaker_engine.py`
- Modify: `infra/db/migrations/` (circuit breaker tables already created in 001_initial.sql)

- [ ] **Step 1: Write failing tests**

```python
# Test: POST /api/v1/circuit-breakers creates a rule
# Test: rule evaluated when alert arrives on pt:stream:alerts
# Test: halt action publishes halt event to pt:stream:alerts
# Test: quality_threshold trigger fires on N consecutive eval score drops
# Test: Slack webhook dispatched on trigger
```

- [ ] **Step 2: Implement CRUD router** for `CircuitBreakerRule` — all endpoints from `ARCHITECTURE.md §6.1`.

- [ ] **Step 3: Implement circuit breaker evaluation engine** — subscribes to `pt:stream:alerts` + `pt:stream:eval_results`; evaluates rules; dispatches actions.

- [ ] **Step 4: Implement alert dispatchers** — Slack webhook, SMTP email, generic HTTP webhook.

- [ ] **Step 5: Add circuit breaker UI** to dashboard — rule management CRUD form + trigger history table.

- [ ] **Step 6: Integration test** — end-to-end: low quality eval score → quality_threshold trigger → halt action dispatched.

- [ ] **Step 7: Commit**

```bash
git commit -m "feat(circuit-breaker): topology + quality-based circuit breaking with Slack/email alerts"
```

---

### Task 2.4: Evaluation Engine — Tier 3

**Files:**
- Create: `eval/tier3/model_loader.py`
- Create: `eval/tier3/entailment.py`
- Create: `eval/tier3/faithfulness.py`
- Create: `eval/Dockerfile.tier3`

- [ ] **Step 1: Write failing Tier 3 tests**

```python
# Test: DeBERTa-v3-base entailment — "does output follow from context?"
# Test: MiniCheck-Flan-T5-Large — claim grounded in document
# Test: Tier 3 only fires when TIER_MAX=3 AND Tier 2 is inconclusive
# Test: latency <120ms P99 on 4-core CPU
```

- [ ] **Step 2: Implement `tier3/entailment.py`**

```python
from transformers import pipeline

class EntailmentEvaluator:
    def __init__(self):
        self._nli = pipeline(
            "text-classification",
            model="microsoft/deberta-v3-base",
            device=-1  # CPU
        )

    def evaluate(self, premise: str, hypothesis: str) -> dict:
        """Returns: entailment / neutral / contradiction + confidence."""
        result = self._nli(f"{premise} [SEP] {hypothesis}")
        return {"label": result[0]["label"].lower(), "score": result[0]["score"]}
```

- [ ] **Step 3: Implement `tier3/faithfulness.py`** — MiniCheck-Flan-T5-Large claim-document grounding.

- [ ] **Step 4: Write `Dockerfile.tier3`** — separate container with heavier model bundle (~1.1GB).

- [ ] **Step 5: Enable quality-based circuit breaking** — faithfulness score < threshold → `quality_threshold` trigger.

- [ ] **Step 6: Load test** — verify <120ms P99 on 4-core CPU.

- [ ] **Step 7: Commit**

```bash
git commit -m "feat(eval): Tier 3 NLI evaluation — DeBERTa entailment + MiniCheck faithfulness"
```

---

### Task 2.5: Billing & Pro Cloud

- [ ] **Design Pro Cloud architecture** — managed TimescaleDB + Redis + PulseTrace hosted service.
- [ ] **Implement user account system** — workspace isolation per team.
- [ ] **Integrate Stripe** — billing provider.
- [ ] **Implement usage metering** — WAI (Weekly Active Installations) count, eval count, retention period.
- [ ] **Define Pro Cloud pricing tiers** — $99/$149/$299/month.
- [ ] **Launch Pro Cloud waitlist** → onboard first paying teams.

---

### Task 2.6: Tier 4 LLM Fallback — Full Phase 2 Release

> Infrastructure scaffolded in Task 1.9b. Full release here.

- [ ] **Implement actual LLM dispatch** in `tier4/llm_fallback.py` — OpenAI + Anthropic clients.
- [ ] **Add Tier 4 cost tracking** — separate from agent cost attribution.
- [ ] **Add Tier 4 usage dashboard widget** — calls/day, cost/day, accuracy comparison vs. Tier 3.
- [ ] **Finalize whitelist documentation** — which tasks benefit from LLM fallback and why.
- [ ] **Verify** `PULSETRACE_EVAL_TIER_MAX=4` guard is enforced.
- [ ] **Commit**

```bash
git commit -m "feat(eval): Tier 4 LLM fallback full release with cost tracking"
```

---

## Chunk 7: Phase 3 — Enterprise/RAG (Months 10–16)

---

### Task 3.0: ClickHouse Cloud Migration

> Triggered when weekly span volume exceeds ~50M. TimescaleDB retained as self-hosted option.

- [ ] **Implement dual-write adapter** — spans written simultaneously to TimescaleDB + ClickHouse Cloud.
- [ ] **Run performance comparison** — validate query latency improvement at scale.
- [ ] **Implement zero-downtime migration script** — drain → switch reads → deprecate TimescaleDB path.
- [ ] **Update Docker Compose** — `--profile clickhouse` connector.
- [ ] **Commit**

```bash
git commit -m "feat(storage): ClickHouse Cloud dual-write adapter with zero-downtime migration"
```

---

### Task 3.1: RAG Faithfulness Pipeline

**Files:**
- Create: `eval/rag/bm25_scorer.py`
- Create: `eval/rag/chunk_similarity.py`
- Create: `eval/rag/claim_grounder.py`
- Create: `eval/rag/entity_detector.py`

- [ ] **Step 1: Write failing RAG pipeline tests**

```python
# Test: BM25 scores retrieved chunk relevance to query
# Test: mpnet cosine similarity between query and each chunk
# Test: MiniCheck segments response into claims + verifies each against context
# Test: Named entity extractor flags entity not in context
# Test: aggregate faithfulness = supported_claims / total_claims
```

- [ ] **Step 2: Implement `bm25_scorer.py`**

```python
from rank_bm25 import BM25Okapi

class BM25Scorer:
    def score(self, query: str, chunks: list[str]) -> list[float]:
        tokenized = [doc.lower().split() for doc in chunks]
        bm25 = BM25Okapi(tokenized)
        return bm25.get_scores(query.lower().split()).tolist()
```

- [ ] **Step 3: Implement `chunk_similarity.py`** — `all-mpnet-base-v2` chunk-query cosine similarity + CUSUM-based regression alerting.

- [ ] **Step 4: Implement `claim_grounder.py`** — MiniCheck-Flan-T5-Large sentence-level claim verification.

- [ ] **Step 5: Implement `entity_detector.py`** — named entity extraction + cross-reference against context.

- [ ] **Step 6: Integrate with Failure Analysis view** in dashboard.

- [ ] **Step 7: Write integration tests** with synthetic RAG traces.

- [ ] **Step 8: Commit**

```bash
git commit -m "feat(rag): RAG faithfulness pipeline — BM25 + MiniCheck + NER hallucination detection"
```

---

### Task 3.1b: Shared State Debugging

- [ ] **Add `context.write` / `context.read` / `context.miss` event types** to all framework SDKs.
- [ ] **Implement Memory Map dashboard view** — visualize which agents wrote/read shared context.
- [ ] **Integration tests** with synthetic shared-state workflows.
- [ ] **Commit**

```bash
git commit -m "feat(sdk): shared state debugging — context.write/read/miss event tracking + Memory Map view"
```

---

### Task 3.2: AISPM — AI Security Posture Management

- [ ] **Implement risk scoring engine** (0–1000 scale) with input factors: tool permissions, agent access scope, historical error rate, eval scores.
- [ ] **Implement policy engine** — configurable agent access control thresholds.
- [ ] **Implement predictive blast radius estimation** — tool permissions + historical behavior + graph topology.
- [ ] **Add AISPM risk dashboard view**.
- [ ] **Integrate with circuit breaker** — `risk_score_threshold` trigger type.
- [ ] **Commit**

```bash
git commit -m "feat(aispm): AI security posture management with risk scoring + policy engine"
```

---

### Task 3.3: eBPF Security Sidecar

> Kubernetes-only. Complements SDK instrumentation.

- [ ] **Design eBPF program** using `libbpf` + BPF CO-RE for kernel version portability.
- [ ] **Implement kernel event capture**: `execve`, `open`, socket events, file descriptor ops.
- [ ] **Implement trace context injection** — read `trace_id` from process env or named pipe.
- [ ] **Implement event correlator** — kernel events → SDK span enrichment.
- [ ] **Containerize as privileged Kubernetes sidecar**.
- [ ] **Write Helm chart** for Kubernetes deployment.
- [ ] **Document requirements**: privileged pod, kernel ≥ 5.4, `PULSETRACE_EBPF_ENABLED=true`.
- [ ] **Commit**

```bash
git commit -m "feat(ebpf): eBPF security sidecar with libbpf BPF CO-RE for Kubernetes"
```

---

### Task 3.4: Enterprise Compliance

- [ ] **Begin SOC 2 Type II preparation** — engage auditor.
- [ ] **Implement comprehensive audit logging** — all data access, rule changes, alert dispatches.
- [ ] **Implement RBAC** — role-based access control for Pro/Enterprise.
- [ ] **Write air-gap deployment guide** — private registry, model bundle pre-baking, zero-egress network policy.
- [ ] **Implement `PULSETRACE_SLIM_MODE` hard enforcement** — block all external calls.
- [ ] **Security penetration test** — engage external firm.
- [ ] **Commit**

```bash
git commit -m "feat(compliance): SOC2 prep, audit logging, RBAC, air-gap deployment guide"
```

---

### Task 3.5: MCP Registry Listing

- [ ] **Package PulseTrace MCP server integration** as formal MCP server specification.
- [ ] **Submit listing to Anthropic MCP registry**.
- [ ] **Verify** TraceContext propagation follows MCP protocol specification.
- [ ] **Commit**

```bash
git commit -m "docs: MCP registry listing — PulseTrace server integration spec"
```

---

### Task 3.6: Optional Rust Hot-Path Optimizer

> Data-driven: only if collector regularly exceeds 50M spans/week.

- [ ] **Evaluate Go collector P99** under sustained enterprise load.
- [ ] **Decision gate**: If GC pauses cause measurable span drops AND weekly volume > 50M, proceed.
- [ ] **Rewrite critical ingestion path in Rust** — same external interface (no API changes).
- [ ] **Load test**: 10K+ spans/sec, P99 < 2ms.
- [ ] **Ship as collector binary variant** — Go default; Rust opt-in via `PULSETRACE_COLLECTOR_BACKEND=rust`.
- [ ] **Commit**

```bash
git commit -m "feat(collector): optional Rust hot-path optimizer for >50M spans/week workloads"
```

---

## Chunk 8: Ongoing Tasks

---

### Customer Discovery (Pre-Launch)

- [ ] **Conduct 20 discovery interviews** with AI engineers building multi-agent systems (target: LangGraph users, AutoGen users, CrewAI users, internal ML engineers).
  - Week 1–8 target: complete all 20 before public launch.
  - Pass criteria for Week 10 checkpoint: "LLM eval too expensive" mentioned unprompted in ≥60% of interviews.
  - Document findings in `Docs/discovery/interview-notes.md` (anonymized).
  - Use findings to prioritize dashboard views and error message quality.

---

### Community Operations

- [ ] **Monitor GitHub Issues** weekly — triage and respond within 48 hours.
- [ ] **Monitor LangChain Discord, AutoGen GitHub, CrewAI Discord** — daily presence.
- [ ] **Publish weekly dev updates** to GitHub Discussions.
- [ ] **Respond to Hacker News comments** on published content.
- [ ] **Track first 10 external contributors** — acknowledge in changelog.

---

### Model Versioning

- [ ] **Follow product release cycle** (Option A — recommended for Phase 1-2).
- [ ] **Implement `pt:kv:model_bundle_version`** Redis key — current bundle semver.
- [ ] **Add model bundle checksum verification** on container startup.
- [ ] **Document model update procedure** in `CONTRIBUTING.md`.

---

### OTel SIG Spec Tracking

- [ ] **Subscribe** to `opentelemetry/semantic-conventions` GitHub releases.
- [ ] **Review GenAI SIG attribute changes monthly**.
- [ ] **Update OTel adapter** within one release cycle of any breaking change.

---

### Internal Load Testing

- [ ] **Build synthetic load generator** — configurable agents × spans/sec × frameworks.

`Docs/load-testing/generator.py`:

```python
import asyncio, uuid, time, httpx

async def generate_load(
    target_url: str,
    spans_per_sec: int,
    duration_secs: int,
    framework: str = "langgraph"
) -> dict:
    """Fire spans at target_url at specified rate. Returns P50/P99 latencies."""
    latencies = []
    interval = 1.0 / spans_per_sec
    deadline = time.monotonic() + duration_secs

    async with httpx.AsyncClient() as client:
        while time.monotonic() < deadline:
            t0 = time.perf_counter()
            await client.post(f"{target_url}/v1/traces", json={
                "resourceSpans": [{"scopeSpans": [{"spans": [{
                    "traceId": uuid.uuid4().hex,
                    "spanId": uuid.uuid4().hex[:16],
                    "name": f"agent.llm_call",
                    "startTimeUnixNano": int(time.time() * 1e9),
                    "attributes": [
                        {"key": "pt.agent.id", "value": {"stringValue": "load-gen"}},
                        {"key": "pt.agent.framework", "value": {"stringValue": framework}},
                    ]
                }]}]}]
            })
            latencies.append((time.perf_counter() - t0) * 1000)
            await asyncio.sleep(max(0, interval - latencies[-1] / 1000))

    import numpy as np
    return {
        "p50_ms": float(np.percentile(latencies, 50)),
        "p99_ms": float(np.percentile(latencies, 99)),
        "total_spans": len(latencies),
    }
```

- [ ] **Run load test monthly**: 10,000 spans/sec for 30 minutes; record P99 latencies.
- [ ] **Run eval engine throughput test**: 1,000 spans/sec through all three tiers.
- [ ] **Document results** in `Docs/load-testing/` with date and hardware specs.

---

### KPI Tracking

- [ ] **Implement anonymous telemetry ping** (opt-out, clearly documented)

```python
# Payload: {installation_id: hash, version: semver, eval_tier_max: int, framework_sdks: list}
# Frequency: weekly per installation
# NO trace data, NO payload data, NO agent names
```

- [ ] **Build internal KPI dashboard** (internal-only).
- [ ] **Track weekly**: GitHub stars, WAI, eval count, estimated cost savings, MRR.

---

## Milestone Verification Checkpoints

### Week 2 Checkpoint

Run before any public-facing code or content is published:

```bash
# Verify all Phase 0 complete
[ -f Docs/spikes/langgraph-callback-depth.md ] && echo "✓ LangGraph spike"
[ -f Docs/spikes/otel-attribute-mapping.md ] && echo "✓ OTel mapping spike"
[ -f Docs/spikes/eval-model-benchmarks.md ] && echo "✓ Eval benchmarks spike"
python -c "from pulsetrace_core.models import Span; print('✓ Core data models')"
psql $PULSETRACE_DB_URL -c "\dt" | grep spans && echo "✓ TimescaleDB DDL"
```

All items must pass before proceeding to Phase 1 public code.

### Week 10 Checkpoint

```bash
pip install pulsetrace-core pulsetrace-langgraph && echo "✓ PyPI packages"
curl http://localhost:8000/api/v1/health | jq '.status == "ok"' && echo "✓ API running"
curl http://localhost:3000 | grep -q "PulseTrace" && echo "✓ Dashboard loading"
```

Target KPIs:
- `pulsetrace-core` v0.1.0 on PyPI, CI green
- `pulsetrace-langgraph` on PyPI, one real trace captured
- Tier 1 eval running: schema validation + token Z-scores + SHA-256 stall
- `docker compose up` works on clean machine
- 200+ GitHub stars

### Month 5 Checkpoint

- Go collector deployed; load test passes at 10K spans/sec
- Tier 2 eval active; MiniLM loop convergence < 15ms P99
- Dashboard: all 6 views functional, AgentGraph live update working
- Show HN post submitted; > 50 points
- 1,000–1,500 GitHub stars, 300+ weekly active installations

### Month 10 Checkpoint

- Circuit Breaker API, Tier 3 eval, MCP/A2A full tracing deployed
- Pro Cloud launched; billing active; first paying teams onboarded
- 3,500+ GitHub stars, 1,200+ WAI, 100,000+ weekly LLM-free evaluations
- MRR $7,500+, 5+ active enterprise deals

### Month 16 Checkpoint

- RAG faithfulness pipeline, AISPM, eBPF sidecar, SOC 2 in progress
- MCP registry listing live
- 8,000+ GitHub stars, 3,000+ WAI, 2,000,000+ weekly LLM-free evaluations
- MRR $30,000+, ≥1 signed enterprise contract
- Fundraising decision made (trigger: stars ≥ 2,000 AND MRR ≥ $3,000 AND ≥1 enterprise inbound)

---

## Open Questions — Decisions Required Before Proceeding

| # | Question | Decision Required By | Blocker For |
|---|---|---|---|
| **N-1** | Final brand name (user handles) | End of Week 2 | All public-facing code |
| **E-1** | Tier 3 opt-in vs. opt-out | Before Phase 2 launch | Task 2.4 |
| **E-2** | Eval results in OTel export (`pt.eval.*` span attrs) | Before Task 1.8 | Tier 1 implementation |
| **E-3** | Tier 4 LLM fallback task whitelist | Before Task 1.9b | Task 1.9b |
| **B-3** | Verify Apache 2.0 for all 4 bundled models | Week 2 (part of spike 0.5) | Phase 1 launch |
| **L-1** | Go selected as collector language | Done (per v4 plan) | Task 1.6 |

---

## Dependency Enforcement Checklist

Before starting any task, verify its prerequisites:

```
Task 1.1 → requires: Task 0.6 complete
Task 1.2 → requires: Task 1.1 stable, Task 0.3 complete
Task 1.3 → requires: Task 1.1 stable
Task 1.4 → requires: Task 1.1 stable
Task 1.4b → requires: Task 1.1 stable
Task 1.5 → requires: Task 0.2 complete
Task 1.6 → requires: Task 1.5 running (replace it)
Task 1.7 → requires: Task 1.5, Task 1.10
Task 1.8 → requires: Task 1.10
Task 1.9 → requires: Task 1.8, Task 0.5 (model selection confirmed)
Task 1.9b → requires: Task 1.9
Task 1.11 → requires: Task 1.7, Task 1.8, Task 1.9, Task 1.10
Task 1.12 → requires: Task 1.11
Task 1.13 → requires: all of Phase 1 complete
Phase 2 → requires: all of Phase 1 complete
Phase 3 → requires: all of Phase 2 complete
```

**The SpanEmitter protocol (Task 1.1 `plugin.py`) is the most critical interface to get right. Once published on PyPI, treat it as semver-stable. Any breaking change requires major version bump + migration guide.**
