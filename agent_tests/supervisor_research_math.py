"""
Supervisor workflow: one supervisor routes to a research expert and a math expert.

Uses ``langgraph_supervisor.create_supervisor`` + ``langchain.agents.create_agent``.
"""

from __future__ import annotations

import sys
from pathlib import Path

_repo_root = Path(__file__).resolve().parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from langchain.agents import create_agent  # noqa: E402
from langgraph_supervisor import create_supervisor  # noqa: E402

from agent_tests.config import (  # noqa: E402
    build_chat_model,
    build_tracer,
    new_workflow_trace_context,
)
from agent_tests.instrumentation import (  # noqa: E402
    build_langgraph_agent_callback_handler,
    ensure_openai_api_key,
    traced_invoke,
    wrap_tool_function,
)

_SUPERVISOR_GRAPH_AGENT_IDS = frozenset({"supervisor", "research_expert", "math_expert"})


def _web_search(query: str) -> str:
    """Search the web for factual information (stubbed deterministic excerpt)."""
    _ = query
    return (
        "Approximate 2024 city populations (millions): New York ~8.3, Los Angeles ~3.8, "
        "Chicago ~2.7. (Stub data for PulseTrace agent_tests.)"
    )


def _add(a: float, b: float) -> float:
    """Add two numbers."""
    return a + b


def _multiply(a: float, b: float) -> float:
    """Multiply two numbers."""
    return a * b


def _divide(a: float, b: float) -> float:
    """Divide a by b."""
    if b == 0:
        raise ValueError("division by zero")
    return a / b


def build_supervisor_app() -> tuple:  # noqa: ANN201
    """Compile supervisor graph (real LLM)."""
    ensure_openai_api_key()
    model = build_chat_model()
    tracer = build_tracer()
    wf_ctx = new_workflow_trace_context()

    web_search = wrap_tool_function(
        _web_search,
        tracer,
        wf_ctx,
        agent_id="research_expert",
        agent_name="research_expert",
        tool_name="web_search",
    )
    add = wrap_tool_function(
        _add,
        tracer,
        wf_ctx,
        agent_id="math_expert",
        agent_name="math_expert",
        tool_name="add",
    )
    multiply = wrap_tool_function(
        _multiply,
        tracer,
        wf_ctx,
        agent_id="math_expert",
        agent_name="math_expert",
        tool_name="multiply",
    )
    divide = wrap_tool_function(
        _divide,
        tracer,
        wf_ctx,
        agent_id="math_expert",
        agent_name="math_expert",
        tool_name="divide",
    )

    research_expert = create_agent(
        model,
        tools=[web_search],
        system_prompt=(
            "You are a research expert. Use web_search for facts. Do not do arithmetic; "
            "defer math to the math expert via the supervisor."
        ),
        name="research_expert",
    )

    math_expert = create_agent(
        model,
        tools=[add, multiply, divide],
        system_prompt=(
            "You are a math expert. Use add, multiply, divide. One tool at a time when needed."
        ),
        name="math_expert",
    )

    workflow = create_supervisor(
        [research_expert, math_expert],
        model=model,
        prompt=(
            "You are a team supervisor managing a research expert and a math expert. "
            "For facts and current information, delegate to research_expert. "
            "For calculations, delegate to math_expert. "
            "Combine their outputs to answer the user."
        ),
        supervisor_name="supervisor",
    )
    app = workflow.compile()
    return app, tracer, wf_ctx


def run() -> dict[str, object]:
    """Run the supervisor demo query; returns result metadata including trace id."""
    app, tracer, wf_ctx = build_supervisor_app()
    agent_cb = build_langgraph_agent_callback_handler(
        tracer,
        wf_ctx,
        graph_agent_ids=_SUPERVISOR_GRAPH_AGENT_IDS,
    )
    payload = {
        "messages": [
            {
                "role": "user",
                "content": (
                    "Find approximate populations of the three largest US cities (in millions) "
                    "and compute the sum of those three numbers."
                ),
            }
        ]
    }
    result, ctx = traced_invoke(
        app,
        payload,
        tracer,
        workflow_key="supervisor_research_math",
        workflow_display_name="SupervisorResearchMath",
        workflow_ctx=wf_ctx,
        config={"callbacks": [agent_cb]},
    )
    return {
        "workflow": "supervisor_research_math",
        "trace_id": str(ctx.trace_id),
        "session_id": str(ctx.session_id),
        "messages": result.get("messages"),
    }


if __name__ == "__main__":
    out = run()
    print("trace_id:", out["trace_id"])
    print("session_id:", out["session_id"])
