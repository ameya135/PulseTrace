# PulseTrace — Multi-Agent Observability Platform

> Self-hosted, open-source observability for production multi-agent AI systems — detects loops, cascading failures, cost overruns, and quality regressions without sending your data to an LLM.

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Docker Compose](https://img.shields.io/badge/deploy-docker%20compose-2496ED)](infra/docker-compose.yml)

---

## Demo

![PulseTrace Dashboard](Docs/assets/dashboard-placeholder.png)

> Screenshot placeholder — will be replaced with a live GIF before v0.1 launch.

---

## Quick Start

Three commands to a running observability stack:

```bash
git clone https://github.com/<org>/pulsetrace
cd pulsetrace
docker compose --profile full -f infra/docker-compose.yml up
```

Services start on:
- Dashboard: http://localhost:3000
- REST API + Swagger: http://localhost:8000/api/docs
- Span Collector (HTTP): http://localhost:4318
- Span Collector (gRPC): localhost:4317

---

## LangGraph Quickstart

```python
from pulsetrace_langgraph import LangGraphTracer
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode
from langgraph.graph import StateGraph

# 1. Create tracer — points to the PulseTrace collector
tracer = LangGraphTracer(
    exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"),
)

# 2. Instrument your graph nodes
class MyState(dict):
    pass

def researcher_node(state: MyState) -> MyState:
    ctx = TraceContext()
    agent = AgentNode(agent_id="researcher", agent_name="Researcher", agent_role="research", framework="langgraph")
    tracer.on_agent_start(ctx, agent)
    # ... your node logic ...
    tracer.on_agent_end(ctx, agent)
    return state

# 3. Wire up your graph as normal
graph = StateGraph(MyState)
graph.add_node("researcher", researcher_node)
# ... add more nodes, edges, etc.
app = graph.compile()
```

Full LangGraph guide: [Docs/quickstart/langgraph.md](Docs/quickstart/langgraph.md)

---

## Framework Support

| Framework | SDK Package | Quickstart |
|-----------|-------------|------------|
| LangGraph | `pulsetrace-langgraph` | [Docs/quickstart/langgraph.md](Docs/quickstart/langgraph.md) |
| AutoGen | `pulsetrace-autogen` | [Docs/quickstart/autogen.md](Docs/quickstart/autogen.md) |
| CrewAI | `pulsetrace-crewai` | [Docs/quickstart/crewai.md](Docs/quickstart/crewai.md) |
| OpenAI Agents SDK | `pulsetrace-openai-agents` | [Docs/quickstart/openai-agents.md](Docs/quickstart/openai-agents.md) |
| Custom / Generic | `pulsetrace-core` | [Docs/quickstart/core.md](Docs/quickstart/core.md) |

---

## What PulseTrace Detects

1. **Inter-agent communication tracing** — full span graph across every agent handoff
2. **Loop & deadlock detection** — DFS + SHA-256 payload hashing + MiniLM cosine similarity
3. **Cascading failure analysis** — propagation paths from root cause to downstream agents
4. **Per-agent cost attribution** — token usage and USD cost per agent, per session
5. **Session-level degradation** — CUSUM drift detection on quality scores over time
6. **Protocol boundary opacity** — MCP/A2A cross-boundary tracing (Phase 2)
7. **Shared state failures** — context.write/read/miss tracking (Phase 3)

---

## Documentation

| Document | Description |
|----------|-------------|
| [Docs/quickstart/langgraph.md](Docs/quickstart/langgraph.md) | LangGraph integration guide |
| [Docs/quickstart/autogen.md](Docs/quickstart/autogen.md) | AutoGen integration guide |
| [Docs/quickstart/crewai.md](Docs/quickstart/crewai.md) | CrewAI integration guide |
| [Docs/quickstart/openai-agents.md](Docs/quickstart/openai-agents.md) | OpenAI Agents SDK guide |
| [Docs/quickstart/core.md](Docs/quickstart/core.md) | Custom/generic SDK guide |
| [Docs/api-reference.md](Docs/api-reference.md) | REST + WebSocket API reference |
| [Docs/deployment.md](Docs/deployment.md) | Self-hosted deployment guide |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Full system architecture |

---

## Architecture Overview

```
Python SDKs (5 packages)
        |
        v  OTLP/HTTP
Go Span Collector (:4317 gRPC / :4318 HTTP)
        |
        v  Redis Streams
Agent Graph Analyzer  +  Hybrid Eval Engine
  (Python / networkx)      (Tier 1-4 pipeline)
        |
        v
TimescaleDB  <-->  FastAPI Server (:8000)
                         |
                         v
                  React Dashboard (:3000)
```

Eval engine processes **60-80% of spans locally** (Tier 1 deterministic + Tier 2 embeddings) with opt-in Tier 4 LLM fallback — no data leaves your infrastructure by default.

---

## License

Apache 2.0. See [LICENSE](LICENSE).
