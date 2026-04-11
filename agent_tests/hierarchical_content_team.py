"""
Hierarchical supervisors: top supervisor -> research_lead / content_lead -> worker agents.

Nested ``create_supervisor`` graphs compiled with explicit ``name=`` for outer routing.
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

_HIERARCHICAL_GRAPH_AGENT_IDS = frozenset(
    {
        "top_supervisor",
        "research_lead",
        "content_lead",
        "fact_checker",
        "data_gatherer",
        "writer",
        "editor",
    }
)


def _verify_claim(claim: str) -> str:
    """Check a factual claim against internal reference notes (stub)."""
    return f"claim check: {claim[:120]} -> plausible (stub)."


def _fetch_data(topic: str) -> str:
    """Gather structured notes for a topic (stub)."""
    return (
        f"Notes on {topic}: key trends include solar capacity growth, battery storage adoption, "
        f"and policy incentives (stub data for PulseTrace)."
    )


def _draft_content(brief: str) -> str:
    """Draft a short paragraph from a brief that includes topic and key facts."""
    return f"Draft: {brief[:800]}"


def _review_content(draft: str) -> str:
    """Review and lightly edit a draft."""
    return f"Edited: {draft[:500]}"


def build_hierarchical_app() -> tuple:  # noqa: ANN201
    ensure_openai_api_key()
    model = build_chat_model()
    tracer = build_tracer()
    wf_ctx = new_workflow_trace_context()

    verify_claim = wrap_tool_function(
        _verify_claim,
        tracer,
        wf_ctx,
        agent_id="fact_checker",
        agent_name="fact_checker",
        tool_name="verify_claim",
    )
    fetch_data = wrap_tool_function(
        _fetch_data,
        tracer,
        wf_ctx,
        agent_id="data_gatherer",
        agent_name="data_gatherer",
        tool_name="fetch_data",
    )
    draft_content = wrap_tool_function(
        _draft_content,
        tracer,
        wf_ctx,
        agent_id="writer",
        agent_name="writer",
        tool_name="draft_content",
    )
    review_content = wrap_tool_function(
        _review_content,
        tracer,
        wf_ctx,
        agent_id="editor",
        agent_name="editor",
        tool_name="review_content",
    )

    fact_checker = create_agent(
        model,
        tools=[verify_claim],
        system_prompt="You verify claims only. Use verify_claim.",
        name="fact_checker",
    )
    data_gatherer = create_agent(
        model,
        tools=[fetch_data],
        system_prompt="You gather research notes. Use fetch_data.",
        name="data_gatherer",
    )
    writer = create_agent(
        model,
        tools=[draft_content],
        system_prompt=(
            "You draft content from research notes. Call draft_content with one string brief "
            "(topic + facts together)."
        ),
        name="writer",
    )
    editor = create_agent(
        model,
        tools=[review_content],
        system_prompt="You edit drafts. Use review_content.",
        name="editor",
    )

    research_sg = create_supervisor(
        [fact_checker, data_gatherer],
        model=model,
        prompt=(
            "You lead the research pod. Route claim checks to fact_checker and broad notes to "
            "data_gatherer. Summarize findings for the top supervisor."
        ),
        supervisor_name="research_lead",
    )
    research_team = research_sg.compile(name="research_lead")

    content_sg = create_supervisor(
        [writer, editor],
        model=model,
        prompt=(
            "You lead the content pod. Use writer for drafting and editor for polish. "
            "Deliver a concise final summary upward."
        ),
        supervisor_name="content_lead",
    )
    content_team = content_sg.compile(name="content_lead")

    top_sg = create_supervisor(
        [research_team, content_team],
        model=model,
        prompt=(
            "You are the top supervisor. For research tasks use research_lead. "
            "For writing and editing use content_lead. Merge outputs into one brief answer."
        ),
        supervisor_name="top_supervisor",
    )
    app = top_sg.compile()
    return app, tracer, wf_ctx


def run() -> dict[str, object]:
    app, tracer, wf_ctx = build_hierarchical_app()
    agent_cb = build_langgraph_agent_callback_handler(
        tracer,
        wf_ctx,
        graph_agent_ids=_HIERARCHICAL_GRAPH_AGENT_IDS,
    )
    payload = {
        "messages": [
            {
                "role": "user",
                "content": (
                    "Research and write a brief summary of renewable energy trends in 2024 "
                    "(2–3 sentences)."
                ),
            }
        ]
    }
    result, ctx = traced_invoke(
        app,
        payload,
        tracer,
        workflow_key="hierarchical_content_team",
        workflow_display_name="HierarchicalContentTeam",
        workflow_ctx=wf_ctx,
        config={"callbacks": [agent_cb]},
    )
    return {
        "workflow": "hierarchical_content_team",
        "trace_id": str(ctx.trace_id),
        "session_id": str(ctx.session_id),
        "messages": result.get("messages"),
    }


if __name__ == "__main__":
    out = run()
    print("trace_id:", out["trace_id"])
    print("session_id:", out["session_id"])
