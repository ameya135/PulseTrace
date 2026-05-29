# I Built an Observability Layer for Multi-Agent AI Systems as an Experiment. Here's What I Learned.

Your multi-agent AI system just failed in production.

You have no idea which agent broke, what it was thinking, or why.

That's the problem I built PulseTrace to solve.

Modern agent systems are starting to look less like single API calls and more like distributed teams. One agent researches, another plans, another writes, another calls tools, another verifies the answer, and somewhere in the middle they pass state back and forth through a framework-specific runtime.

When that works, it feels magical.

When it fails, the debugging experience is rough.

The HTTP request may still return `200`. Your service dashboard may still look green. Your logs may show that each individual component "completed." But the actual agent workflow might be stuck in a loop, silently reusing stale context, calling the wrong tool, escalating cost across retries, or producing outputs that are gradually getting worse.

That gap is what led me to build PulseTrace: a self-hosted observability layer for production multi-agent AI systems.

This started as an experiment. I wanted to understand what an observability stack would look like if it treated agent behavior as the first-class thing to monitor, rather than treating LLM calls as just another HTTP dependency.

Here is what I learned.

## The Problem: Multi-Agent Systems Are Opaque by Default

Traditional observability tools are excellent at infrastructure and services.

Datadog, Grafana, Prometheus, OpenTelemetry backends, and similar systems can tell you a lot:

- request latency
- error rate
- service saturation
- database performance
- container health
- traces across microservices

That is useful, but it is not enough for multi-agent systems.

In a normal backend service, a trace usually represents a mostly linear path through services. A request enters an API, touches a database, calls another service, and returns.

In an agent system, the workflow is often non-linear. Agents hand off to other agents. They call tools. They retry. They read and write shared memory. They may branch, converge, loop, or delegate work to a different framework entirely.

The failure modes are different.

An agent can fail without throwing an exception. It can:

- hand a task back and forth forever
- produce the same answer in slightly different words
- pass a bad intermediate result downstream
- spend most of the budget in one hidden sub-agent
- read stale shared state
- lose trace context across an MCP or A2A boundary
- degrade in quality over a long session while latency stays fine

Existing LLM observability tools help with prompts, completions, and evaluations, but many are tied closely to a specific framework, hosted workflow, or evaluation model. I wanted something that was framework-agnostic, OpenTelemetry-native, and self-hosted.

The requirement was simple:

> I should be able to observe a LangGraph workflow, an AutoGen workflow, a CrewAI workflow, an OpenAI Agents workflow, or a custom agent system through the same data model.

And I wanted the default path to avoid sending production payloads to an external LLM just to understand whether the system was misbehaving.

## What PulseTrace Is

PulseTrace is a self-hosted, open-source observability platform for production multi-agent AI systems.

It instruments agent frameworks, emits OpenTelemetry-compatible spans, builds a live agent graph, detects loops and cascading failures, attributes token cost per agent, evaluates quality through local-first checks, and exposes the result through an API and dashboard.

The high-level architecture looks like this:

```text
Python SDKs
  -> OTLP HTTP/gRPC collector
  -> Redis Streams
  -> Python analyzer + evaluation engine
  -> TimescaleDB / optional ClickHouse
  -> FastAPI server
  -> React dashboard
```

Or visually:

```mermaid
flowchart LR
  A["Agent App + PulseTrace SDK"] -->|OTLP HTTP/gRPC| B["Go Collector"]
  B -->|Redis Streams| C["Analyzer"]
  B -->|Redis Streams| D["Eval Engine"]
  C --> E["TimescaleDB"]
  D --> E
  C --> F["Alerts + Graph Cache"]
  D --> F
  E --> G["FastAPI"]
  F --> G
  G -->|REST + WebSocket| H["React Dashboard"]
```

At the SDK layer, PulseTrace captures agent spans and traces:

- agent start and end
- LLM calls
- tool calls
- handoffs
- messages
- retries and failures
- token usage
- model name
- latency
- cost
- framework metadata
- shared context events

The key idea is that an agent workflow should be visible as both a trace and a graph.

A timeline can tell you when spans happened.

A graph can tell you why the workflow behaved the way it did.

## How I Built It: Stack Decisions

PulseTrace ended up as a multi-language system because each part of the stack has a different job.

### Go for the Collector

The collector is the hot path. It receives OTLP spans over HTTP or gRPC, parses them, batches them, and publishes them into Redis Streams.

I chose Go for the production collector because it is a good fit for telemetry pipelines:

- lightweight concurrency with goroutines
- predictable operational profile
- good OpenTelemetry ecosystem support
- simple static deployment
- strong enough performance without making the first version too complex

The collector batches spans and shards them by `trace_id`, so spans from the same trace preserve useful ordering while the system can still spread work across multiple batchers.

There is also a Rust collector in the repo as an optional high-performance path. I do not treat Rust as the default because I do not want to optimize the hardest part of the system before the operational bottleneck is proven. The Go collector is the pragmatic default; Rust is the escape hatch if GC or throughput becomes a measured problem.

### Python for the Analyzer and Evaluation Engine

The analyzer and evaluation engine are Python because that is where the agent and ML ecosystems live.

The analyzer builds an in-memory graph of agent interactions and runs graph algorithms:

- DFS for cycle detection
- SHA-256 state hashing for stalls
- BFS-style traversal for cascading failure attribution
- a session finite-state machine for health transitions

The evaluation engine runs a tiered pipeline:

- Tier 1: deterministic checks such as status, token statistics, isolation forest anomalies, and state hashing
- Tier 2: local embeddings for semantic drift and loop convergence
- Tier 3: local NLI and fact-checking models when enabled
- Tier 4: external LLM fallback only when explicitly configured

The design goal is to answer most operational questions without calling an LLM judge.

If a span has error status, that is not an LLM problem.

If an agent is producing the same state hash repeatedly, that is not an LLM problem.

If two outputs are semantically converging over and over, local embeddings can often detect that.

LLM fallback should be the exception, not the default.

### React for the Dashboard

The dashboard is a React and TypeScript app because the UI is interactive and graph-heavy.

It includes views for:

- Agent Graph
- Trace Timeline
- Trace Explorer
- Latency
- Failure Analysis
- Loop Alerts
- Cost Attribution
- Session Analytics
- Tier 4 Usage
- Memory Map
- Security (AISPM)

React Flow is a natural fit for the agent graph, while normal charting components handle cost, latency, timelines, and session analytics.

The dashboard talks only to the FastAPI server over REST and WebSocket. It does not connect directly to Redis or the database.

That boundary matters. The API server becomes the control plane: auth, RBAC, filtering, audit, WebSocket mediation, and data access all stay server-side.

## Two Design Decisions That Mattered

The first important decision was using OpenTelemetry as the ingestion model.

I did not want PulseTrace to invent a completely new tracing protocol. The SDKs emit OTLP-style spans, and the collector accepts OTLP over HTTP and gRPC. That means PulseTrace can fit into the broader observability ecosystem instead of becoming a dead-end integration.

The second important decision was using Redis Streams as the internal bus.

The collector should not know how the analyzer works. The analyzer should not block ingestion. The evaluation engine should be able to crash, restart, or scale independently. Redis Streams made that simple enough for a self-hosted stack.

Kafka would be more powerful at larger scale, but it would also make local deployment heavier. PulseTrace's default deployment target is a single-command Docker Compose stack, so Redis is the better tradeoff for now.

## The Hard Parts

The hardest parts were not the obvious ones.

Building an API server was straightforward. Rendering charts was straightforward. Writing basic SDK hooks was manageable.

The hard parts were the edges between systems.

### Correlating Async Agent Spans Across Processes

Agent systems do not always run in a neat call stack.

One agent may trigger another. A tool call may cross a process boundary. An MCP server may receive a request that originated inside a LangGraph node. A workflow may combine multiple frameworks.

If trace context disappears at those boundaries, the whole picture breaks.

PulseTrace uses W3C-style trace context and PulseTrace-specific attributes to keep spans connected. That sounds simple, but the implementation has to be forgiving. Some frameworks expose clean lifecycle hooks. Some require manual reporting. Some expose token usage consistently. Others do not.

The lesson: framework-agnostic instrumentation is less about writing one perfect abstraction and more about designing a common data model that can tolerate messy adapters.

### Streaming Trace Data Without Blocking Agent Execution

An observability SDK should not break the application it observes.

That principle shaped the exporter design.

The SDK has a batch exporter that queues spans in the background and flushes them periodically. If the collector is unavailable, the application continues. If the queue fills up, old spans can be dropped instead of blocking the agent workflow.

That is an uncomfortable tradeoff if you want perfect telemetry, but it is the right tradeoff for production agents.

I would rather lose some observability data than cause a customer-facing agent to hang because the monitoring pipeline slowed down.

### Visualizing Agent Graphs Instead of Linear Call Stacks

Most trace UIs are built around a waterfall.

That works well when execution is mostly linear. Agent systems often are not.

A multi-agent workflow might look like:

```text
triage_agent
  -> billing_agent
  -> technical_agent
  -> triage_agent
```

In a timeline, that can look like a list of successful spans.

In a graph, it is obviously a cycle.

This is why PulseTrace treats the graph as a first-class object. Nodes represent agents. Edges represent handoffs, messages, or tool interactions. Cycles can be highlighted. Downstream dependencies can be inspected. Failure propagation can be followed through the topology.

The insight is simple:

> Agent systems are graph-shaped, so the observability UI should be graph-aware.

### Separating "Detected" From "Actionable"

It is easy to detect a lot of things.

It is harder to decide which ones deserve action.

A slightly high token count may be normal. A long-running span may be expected. A semantic similarity score may be suspicious but not conclusive.

That is why the evaluation engine uses tiers and confidence. Cheap checks run first. More expensive checks only run when earlier results are inconclusive. Circuit breaker rules can then decide whether to alert, halt, pause, or reroute.

Detection without action becomes dashboard noise.

Action without confidence becomes dangerous automation.

## Demo: What It Looks Like

The dashboard is designed around the questions I actually want answered while debugging an agent workflow:

- What agents participated in this session?
- Which agent called which tool?
- Where did the handoff happen?
- Did the workflow form a loop?
- Which agent caused the failure?
- How much did each agent cost?
- Did quality drift during the session?
- Which context keys were written, read, or missed?

The repo currently includes a placeholder dashboard image here:

```markdown
![PulseTrace Dashboard](Docs/assets/dashboard-placeholder.png)
```

For a real Medium post, I would replace that with either:

- a screenshot of the Agent Graph view
- a GIF of a trace updating in real time
- a short walkthrough of a 3-agent RAG pipeline

For example:

```text
User query
  -> retriever_agent
  -> summarizer_agent
  -> verifier_agent
  -> final response
```

In PulseTrace, that would show up as:

- a graph of the three agents
- a trace timeline of each span
- token and latency data per hop
- retrieved context events if tracked
- RAG faithfulness evaluation if retrieval chunks are attached
- cost attribution by agent and model

Instrumentation is intentionally small. A simplified LangGraph example looks like this:

```python
from pulsetrace_langgraph import LangGraphTracer
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode

tracer = LangGraphTracer(
    exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"),
)

def researcher_node(state):
    ctx = TraceContext()
    agent = AgentNode(
        agent_id="researcher",
        agent_name="Researcher",
        agent_role="research",
        framework="langgraph",
    )

    tracer.on_agent_start(ctx, agent)
    # your agent logic here
    tracer.on_agent_end(ctx, agent)

    return state
```

The full stack runs locally with Docker Compose:

```bash
docker compose --profile full -f infra/docker-compose.yml up
```

That starts the collector, Redis, TimescaleDB, analyzer, eval engine, API server, and dashboard.

## What I Would Do Differently

There are a few things I would revisit if I were starting from scratch.

### 1. Start With the Event Model Even Earlier

The most important part of PulseTrace is not the dashboard or the collector. It is the data model.

Once you decide what a span, agent, handoff, context event, evaluation result, and alert look like, every other component starts to orbit around that schema.

I would spend even more time up front designing the canonical event model and mapping every framework adapter into it.

Framework-specific code changes often. The event model should change slowly.

### 2. Treat the Dashboard as a Debugger, Not a Reporting Tool

Early dashboard thinking can drift toward charts because charts are familiar.

But the most valuable UI for agents is closer to a debugger:

- show me the graph
- show me the failing path
- show me the context state
- show me why this alert fired
- show me the agent that caused the cascade

I would push that debugger mental model even harder from day one.

### 3. Be Stricter About "Optional" Features

PulseTrace has several advanced paths: Tier 3 models, Tier 4 LLM fallback, AISPM, eBPF, ClickHouse, and the Rust collector.

Each one is useful, but each one also increases explanation cost.

If I were turning the experiment into a public launch, I would be very explicit about the default core:

- SDKs
- collector
- Redis Streams
- analyzer
- local-first eval
- TimescaleDB
- API
- dashboard

Then I would present everything else as optional expansion.

This matters because developers trust tools that are easy to reason about. Too many advanced features in the first explanation can make the architecture feel larger than it needs to be.

### 4. Benchmark Before Making Performance Claims

The collector is designed around high-throughput telemetry ingestion, and the docs describe targets like 10,000 spans per second and low P99 latency from receive to Redis publish.

But for a public article, I would separate design targets from measured results.

Engineers notice when a post blurs that line.

The better framing is:

> This is the performance target the architecture was designed around. Here is the benchmark I still need to publish.

That is more honest and more useful.

## The Bigger Lesson

Building PulseTrace changed how I think about agent observability.

At first, I thought the problem was "LLM tracing."

Now I think that is too narrow.

The real problem is behavioral observability for systems that reason, delegate, call tools, and mutate shared context.

For that kind of system, the useful unit is not just a span. It is:

- the span
- the agent that produced it
- the graph edge it created
- the context it read or wrote
- the model and tokens it used
- the cost it accumulated
- the quality signal it generated
- the downstream agents it affected

That is the layer PulseTrace tries to build.

It is still an experiment, but the direction feels right: agent systems need observability that understands agents as agents, not just services making HTTP calls.

If you are building multi-agent systems and want to try this early, check out the GitHub repo or reach out.

The next article I would write in this series:

> How to Detect Loops and Cascading Failures in Multi-Agent AI Workflows

Because once you can see the graph, the next question is obvious:

How do you know when the graph is going wrong?
