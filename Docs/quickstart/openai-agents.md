# OpenAI Agents SDK Quickstart — PulseTrace

This guide shows how to instrument an [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) workflow with PulseTrace.

## Prerequisites

- PulseTrace running locally (`docker compose --profile full -f infra/docker-compose.yml up`)
- Python 3.11+
- OpenAI Agents SDK installed (`pip install openai-agents`)

## Install

```bash
pip install pulsetrace-openai-agents
```

## Minimal Example

```python
from pulsetrace_openai_agents import OpenAIAgentsTracer
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode

from agents import Agent, Runner

# 1. Create tracer
tracer = OpenAIAgentsTracer(
    exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"),
)

# 2. Define your agent as normal
agent = Agent(
    name="Assistant",
    instructions="You are a helpful assistant.",
    model="gpt-4o",
)

# 3. Wrap runner calls with tracer
ctx = TraceContext()
agent_node = AgentNode(
    agent_id="assistant-01",
    agent_name="Assistant",
    agent_role="assistant",
    framework="openai-agents",
)

tracer.on_agent_start(ctx, agent_node)

# Run the agent
result = Runner.run_sync(agent, "What is multi-agent observability?")

# Record LLM response token usage
tracer.record_llm_response(
    ctx=ctx,
    agent_id="assistant-01",
    model="gpt-4o",
    input_tokens=result.raw_responses[-1].usage.input_tokens,
    output_tokens=result.raw_responses[-1].usage.output_tokens,
    cost_usd=None,  # optional — compute from token counts if needed
)

tracer.on_agent_end(ctx, agent_node)

print(result.final_output)
```

## Multi-Agent Handoff Example

```python
from pulsetrace_openai_agents import OpenAIAgentsTracer
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode
from agents import Agent, Runner, handoff

tracer = OpenAIAgentsTracer(exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"))

# Define specialist agents
billing_agent = Agent(
    name="BillingAgent",
    instructions="Handle billing and payment questions.",
    model="gpt-4o-mini",
)

support_agent = Agent(
    name="SupportAgent",
    instructions="Handle general support requests. For billing issues, hand off to BillingAgent.",
    model="gpt-4o-mini",
    handoffs=[handoff(billing_agent)],
)

ctx = TraceContext()

# Trace triage agent
triage_node = AgentNode(agent_id="support-01", agent_name="SupportAgent", agent_role="triage", framework="openai-agents")
tracer.on_agent_start(ctx, triage_node)

result = Runner.run_sync(support_agent, "I was charged twice for my subscription.")

# If a handoff occurred, emit the handoff span
if result.last_agent.name == "BillingAgent":
    tracer.on_message(ctx, {
        "event": "handoff",
        "source_agent_id": "support-01",
        "target_agent_id": "billing-01",
    })

    billing_node = AgentNode(agent_id="billing-01", agent_name="BillingAgent", agent_role="billing", framework="openai-agents")
    tracer.on_agent_start(ctx, billing_node)
    tracer.on_agent_end(ctx, billing_node)

tracer.on_agent_end(ctx, triage_node)
```

## Tracing Tool Calls

```python
from pulsetrace_core.models import Span
from datetime import UTC, datetime
import uuid

def traced_tool_call(tracer: OpenAIAgentsTracer, ctx: TraceContext, tool_name: str) -> None:
    tool_span = Span(
        span_id=uuid.uuid4(),
        trace_id=ctx.trace_id,
        parent_span_id=ctx.span_id,
        session_id=ctx.session_id,
        agent_id="assistant-01",
        agent_name="Assistant",
        framework="openai-agents",
        operation_type="tool_call",
        start_time=datetime.now(tz=UTC),
        end_time=datetime.now(tz=UTC),
        otel_attributes={"pt.tool.name": tool_name},
    )
    tool_span.duration_ms = 120.0
    tracer.on_tool_call(ctx, tool_span)
```

## Async Usage

```python
import asyncio
from agents import Runner

async def main():
    ctx = TraceContext()
    agent_node = AgentNode(agent_id="assistant-01", agent_name="Assistant", agent_role="assistant", framework="openai-agents")
    tracer.on_agent_start(ctx, agent_node)

    result = await Runner.run(agent, "Explain distributed tracing in 2 sentences.")

    tracer.record_llm_response(
        ctx=ctx,
        agent_id="assistant-01",
        model="gpt-4o",
        input_tokens=result.raw_responses[-1].usage.input_tokens,
        output_tokens=result.raw_responses[-1].usage.output_tokens,
    )
    tracer.on_agent_end(ctx, agent_node)
    return result.final_output

asyncio.run(main())
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PULSETRACE_CAPTURE_PAYLOADS` | `false` | Set `true` to store input/output payloads in spans |
| `PULSETRACE_REDACT_PAYLOADS` | `false` | Redact payload content (stores size only) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://localhost:4318` | Collector endpoint |

## Viewing Traces

Open http://localhost:3000. The REST API is at http://localhost:8000/api/docs.

## Next Steps

- [Core/Custom SDK Quickstart](core.md)
- [API Reference](../api-reference.md)
- [Deployment Guide](../deployment.md)
