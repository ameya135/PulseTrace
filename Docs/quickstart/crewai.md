# CrewAI Quickstart — PulseTrace

This guide shows how to instrument a CrewAI `Crew` workflow with PulseTrace.

## Prerequisites

- PulseTrace running locally (`docker compose --profile full -f infra/docker-compose.yml up`)
- Python 3.11+
- CrewAI installed (`pip install crewai`)

## Install

```bash
pip install pulsetrace-crewai
```

## Minimal Example

```python
from pulsetrace_crewai import CrewAITracer
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode

from crewai import Agent, Task, Crew, Process

# 1. Create tracer
tracer = CrewAITracer(
    exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"),
)

# 2. Define your CrewAI agents and tasks as normal
researcher = Agent(
    role="Senior Research Analyst",
    goal="Uncover cutting-edge developments in AI observability",
    backstory="You work at a leading AI lab. Your expertise is spotting emerging trends.",
    verbose=True,
)

writer = Agent(
    role="Tech Content Strategist",
    goal="Craft compelling content on AI observability",
    backstory="You are a content strategist with a deep technical background.",
    verbose=True,
)

research_task = Task(
    description="Research the latest trends in multi-agent observability.",
    expected_output="A bullet-point summary of 5 key trends.",
    agent=researcher,
)

write_task = Task(
    description="Write a blog post about multi-agent observability using the research.",
    expected_output="A 500-word blog post.",
    agent=writer,
)

# 3. Create a shared TraceContext for the crew run
ctx = TraceContext()

# 4. Emit crew kickoff span
tracer.on_crew_kickoff(ctx, workflow_name="ai_observability_blog")

# 5. Trace each agent
researcher_node = AgentNode(
    agent_id="researcher",
    agent_name="Senior Research Analyst",
    agent_role="research",
    framework="crewai",
)
writer_node = AgentNode(
    agent_id="writer",
    agent_name="Tech Content Strategist",
    agent_role="writing",
    framework="crewai",
)

tracer.on_agent_start(ctx, researcher_node)

# Create and run the crew
crew = Crew(
    agents=[researcher, writer],
    tasks=[research_task, write_task],
    process=Process.sequential,
    verbose=True,
)

result = crew.kickoff()

tracer.on_agent_end(ctx, researcher_node)
tracer.on_agent_end(ctx, writer_node)
```

## Tracing Task Handoffs

To capture when the crew hands off from one agent to another:

```python
# After researcher task completes, before writer task starts
tracer.on_message(ctx, {
    "event": "handoff",
    "source_agent_id": "researcher",
    "target_agent_id": "writer",
})
```

## Tracing Tool Usage

```python
from pulsetrace_core.models import Span
from datetime import UTC, datetime
import uuid

# Build a tool span and emit it
tool_span = Span(
    span_id=uuid.uuid4(),
    trace_id=ctx.trace_id,
    parent_span_id=ctx.span_id,
    session_id=ctx.session_id,
    agent_id="researcher",
    agent_name="Senior Research Analyst",
    framework="crewai",
    operation_type="tool_call",
    start_time=datetime.now(tz=UTC),
    end_time=datetime.now(tz=UTC),
    otel_attributes={"pt.tool.name": "SerperDevTool"},
)
tool_span.duration_ms = 350.0
tracer.on_tool_call(ctx, tool_span)
```

## Parallel Crew Example

```python
from crewai import Crew, Process

# Trace all agents before parallel execution
for node in [researcher_node, writer_node]:
    tracer.on_agent_start(ctx, node)

crew = Crew(
    agents=[researcher, writer],
    tasks=[research_task, write_task],
    process=Process.hierarchical,
    manager_llm="gpt-4o",
    verbose=True,
)

result = crew.kickoff()

for node in [researcher_node, writer_node]:
    tracer.on_agent_end(ctx, node)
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

- [OpenAI Agents Quickstart](openai-agents.md)
- [API Reference](../api-reference.md)
- [Deployment Guide](../deployment.md)
