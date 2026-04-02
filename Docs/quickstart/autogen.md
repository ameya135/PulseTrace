# AutoGen Quickstart — PulseTrace

This guide shows how to instrument an AutoGen `ConversableAgent` / `GroupChat` workflow with PulseTrace.

## Prerequisites

- PulseTrace running locally (`docker compose --profile full -f infra/docker-compose.yml up`)
- Python 3.11+
- AutoGen installed (`pip install pyautogen`)

## Install

```bash
pip install pulsetrace-autogen
```

## Minimal Example

```python
from pulsetrace_autogen import AutoGenTracer
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode

import autogen

# 1. Create tracer
tracer = AutoGenTracer(
    exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"),
)

# 2. Configure your AutoGen agents as normal
config_list = [{"model": "gpt-4o", "api_key": "YOUR_OPENAI_KEY"}]

assistant = autogen.AssistantAgent(
    name="assistant",
    llm_config={"config_list": config_list},
)
user_proxy = autogen.UserProxyAgent(
    name="user_proxy",
    human_input_mode="NEVER",
    max_consecutive_auto_reply=2,
)

# 3. Wrap initiate_chat with tracer calls
ctx = TraceContext()

assistant_node = AgentNode(
    agent_id="assistant",
    agent_name="assistant",
    agent_role="assistant",
    framework="autogen",
)
user_node = AgentNode(
    agent_id="user_proxy",
    agent_name="user_proxy",
    agent_role="user",
    framework="autogen",
)

tracer.on_agent_start(ctx, assistant_node)
tracer.on_agent_start(ctx, user_node)

# Emit message span for the initial request
tracer.on_message(ctx, {
    "event": "message_send",
    "source_agent_id": "user_proxy",
    "target_agent_id": "assistant",
})

user_proxy.initiate_chat(
    assistant,
    message="Summarize the key features of PulseTrace.",
    max_turns=2,
)

tracer.on_agent_end(ctx, assistant_node)
tracer.on_agent_end(ctx, user_node)
```

## Recording LLM Token Usage

AutoGen does not expose token counts via callbacks by default. Use `record_llm_call()` after each reply to capture usage:

```python
# After assistant replies, record token usage manually
tracer.record_llm_call(
    agent_id="assistant",
    ctx=ctx,
    model="gpt-4o",
    input_tokens=512,
    output_tokens=128,
    cost_usd=0.0024,
)
```

## GroupChat Example

```python
from pulsetrace_autogen import AutoGenTracer
from pulsetrace_core.exporter import OTLPHTTPExporter
from pulsetrace_core.context import TraceContext
from pulsetrace_core.models import AgentNode
import autogen

tracer = AutoGenTracer(exporter=OTLPHTTPExporter(endpoint="http://localhost:4318"))

researcher = autogen.AssistantAgent("researcher", llm_config={"config_list": config_list})
writer = autogen.AssistantAgent("writer", llm_config={"config_list": config_list})
user_proxy = autogen.UserProxyAgent("user_proxy", human_input_mode="NEVER", max_consecutive_auto_reply=1)

groupchat = autogen.GroupChat(agents=[user_proxy, researcher, writer], messages=[], max_round=4)
manager = autogen.GroupChatManager(groupchat=groupchat, llm_config={"config_list": config_list})

ctx = TraceContext()

# Trace each participant
for name, role in [("researcher", "research"), ("writer", "writing"), ("user_proxy", "user")]:
    node = AgentNode(agent_id=name, agent_name=name, agent_role=role, framework="autogen")
    tracer.on_agent_start(ctx, node)

# Emit GroupChat handoff between agents
tracer.on_message(ctx, {
    "event": "handoff",
    "source_agent_id": "researcher",
    "target_agent_id": "writer",
})

user_proxy.initiate_chat(manager, message="Write a blog post about multi-agent systems.", max_turns=4)

for name, role in [("researcher", "research"), ("writer", "writing"), ("user_proxy", "user")]:
    node = AgentNode(agent_id=name, agent_name=name, agent_role=role, framework="autogen")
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

- [CrewAI Quickstart](crewai.md)
- [API Reference](../api-reference.md)
- [Deployment Guide](../deployment.md)
