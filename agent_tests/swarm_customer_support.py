"""
Swarm workflow: triage, flight, and hotel agents with mutual handoffs.

Uses ``langgraph_swarm.create_swarm`` + ``create_handoff_tool`` + ``langchain.agents.create_agent``.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

# `python agent_tests/this_file.py` only adds `agent_tests/` to sys.path; repo root is required
# for `from agent_tests...` imports.
_repo_root = Path(__file__).resolve().parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from langchain.agents import create_agent  # noqa: E402
from langchain.agents.middleware import wrap_model_call  # noqa: E402
from langchain_core.messages import AIMessage, ToolMessage  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph_swarm import create_handoff_tool, create_swarm  # noqa: E402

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

_SWARM_GRAPH_AGENT_IDS = frozenset({"triage_agent", "flight_agent", "hotel_agent"})


def _repair_orphaned_tool_calls(messages: list) -> list:
    """Ensure every ``tool_call_id`` in an ``AIMessage`` has a matching ``ToolMessage``.

    When ``langgraph_swarm`` processes a handoff, the swarm may drop tool
    responses for non-handoff tool calls made in the same assistant turn,
    leaving orphaned ``tool_call_id`` entries.  The OpenAI API rejects such
    histories with a 400.  This function injects synthetic ``ToolMessage``
    placeholders so the history stays valid.
    """
    responded_ids: set[str] = set()
    for msg in messages:
        if isinstance(msg, ToolMessage) and msg.tool_call_id:
            responded_ids.add(msg.tool_call_id)

    repaired: list = []
    for msg in messages:
        repaired.append(msg)
        if not isinstance(msg, AIMessage):
            continue
        for tc in getattr(msg, "tool_calls", None) or []:
            tc_id = tc.get("id") if isinstance(tc, dict) else getattr(tc, "id", None)
            if tc_id and tc_id not in responded_ids:
                repaired.append(
                    ToolMessage(
                        content="[tool call interrupted by agent handoff]",
                        tool_call_id=tc_id,
                    )
                )
                responded_ids.add(tc_id)
    return repaired


@wrap_model_call
def _sequential_tool_calls_middleware(request: object, handler: object) -> object:  # noqa: ANN001,ANN202
    """Enforce sequential tool calls and repair orphaned ``tool_call_id`` entries.

    ``create_agent`` uses ``bind_tools(**request.model_settings)``; base
    ``model_kwargs`` are not applied there, so we inject
    ``parallel_tool_calls=False`` via ``model_settings``.

    Additionally, swarm handoffs can leave assistant messages whose
    ``tool_calls`` lack matching ``ToolMessage`` responses.  We repair
    those before calling the model to avoid OpenAI 400 errors.
    """
    merged = {**request.model_settings, "parallel_tool_calls": False}
    repaired = _repair_orphaned_tool_calls(request.messages)
    return handler(request.override(model_settings=merged, messages=repaired))


def _search_flights(
    departure_airport: str, arrival_airport: str, date: str
) -> list[dict[str, str]]:
    """Search available flights by airport codes and date (YYYY-MM-DD)."""
    return [
        {
            "id": "flt-1",
            "departure_airport": departure_airport.upper(),
            "arrival_airport": arrival_airport.upper(),
            "date": date,
            "airline": "PulseAir",
        }
    ]


def _book_flight(flight_id: str) -> str:
    """Book a flight by id for the current user."""
    return f"booked flight {flight_id}"


def _search_hotels(location: str, check_in: str, check_out: str) -> list[dict[str, str]]:
    """Search hotels by city and stay dates (YYYY-MM-DD)."""
    return [
        {
            "id": "htl-1",
            "location": location,
            "check_in": check_in,
            "check_out": check_out,
            "name": "PulseTrace Inn",
        }
    ]


def _book_hotel(hotel_id: str) -> str:
    """Book a hotel by id for the current user."""
    return f"booked hotel {hotel_id}"


def build_swarm_app() -> tuple:  # noqa: ANN201
    """Compile swarm graph with checkpointer (real LLM)."""
    ensure_openai_api_key()
    model = build_chat_model()
    tracer = build_tracer()
    wf_ctx = new_workflow_trace_context()

    search_flights = wrap_tool_function(
        _search_flights,
        tracer,
        wf_ctx,
        agent_id="flight_agent",
        agent_name="flight_agent",
        tool_name="search_flights",
    )
    book_flight = wrap_tool_function(
        _book_flight,
        tracer,
        wf_ctx,
        agent_id="flight_agent",
        agent_name="flight_agent",
        tool_name="book_flight",
    )
    search_hotels = wrap_tool_function(
        _search_hotels,
        tracer,
        wf_ctx,
        agent_id="hotel_agent",
        agent_name="hotel_agent",
        tool_name="search_hotels",
    )
    book_hotel = wrap_tool_function(
        _book_hotel,
        tracer,
        wf_ctx,
        agent_id="hotel_agent",
        agent_name="hotel_agent",
        tool_name="book_hotel",
    )

    to_flight = create_handoff_tool(
        agent_name="flight_agent",
        description="Transfer to the flight specialist for booking flights.",
    )
    to_hotel = create_handoff_tool(
        agent_name="hotel_agent",
        description="Transfer to the hotel specialist for lodging.",
    )
    to_triage = create_handoff_tool(
        agent_name="triage_agent",
        description="Transfer back to triage for a new request or escalation.",
    )

    triage_agent = create_agent(
        model,
        tools=[to_flight, to_hotel],
        system_prompt=(
            "You are triage for travel. Classify the request and hand off: "
            "flights -> flight_agent, hotels -> hotel_agent. Keep replies short."
        ),
        name="triage_agent",
        middleware=[_sequential_tool_calls_middleware],
    )

    flight_agent = create_agent(
        model,
        tools=[search_flights, book_flight, to_hotel, to_triage],
        system_prompt=(
            "You are the flight specialist. Use search_flights and book_flight. "
            "Coordinate with hotel_agent when the user needs both."
        ),
        name="flight_agent",
        middleware=[_sequential_tool_calls_middleware],
    )

    hotel_agent = create_agent(
        model,
        tools=[search_hotels, book_hotel, to_flight, to_triage],
        system_prompt=(
            "You are the hotel specialist. Use search_hotels and book_hotel. "
            "Coordinate with flight_agent when needed."
        ),
        name="hotel_agent",
        middleware=[_sequential_tool_calls_middleware],
    )

    checkpointer = InMemorySaver()
    workflow = create_swarm(
        [triage_agent, flight_agent, hotel_agent],
        default_active_agent="triage_agent",
    )
    app = workflow.compile(checkpointer=checkpointer)
    return app, tracer, wf_ctx, checkpointer


def run() -> dict[str, object]:
    app, tracer, wf_ctx, _cp = build_swarm_app()
    thread_id = str(uuid.uuid4())
    agent_cb = build_langgraph_agent_callback_handler(
        tracer,
        wf_ctx,
        graph_agent_ids=_SWARM_GRAPH_AGENT_IDS,
    )
    config = {
        "configurable": {"thread_id": thread_id, "user_id": "agent_tests_user_1"},
        "callbacks": [agent_cb],
    }
    payload = {
        "messages": [
            {
                "role": "user",
                "content": (
                    "I need to fly from BOS to JFK next Friday and book a hotel in New York "
                    "for 2 nights."
                ),
            }
        ]
    }
    result, ctx = traced_invoke(
        app,
        payload,
        tracer,
        workflow_key="swarm_customer_support",
        workflow_display_name="SwarmCustomerSupport",
        workflow_ctx=wf_ctx,
        config=config,
    )
    return {
        "workflow": "swarm_customer_support",
        "trace_id": str(ctx.trace_id),
        "session_id": str(ctx.session_id),
        "thread_id": thread_id,
        "messages": result.get("messages"),
    }


if __name__ == "__main__":
    out = run()
    print("trace_id:", out["trace_id"])
    print("thread_id:", out["thread_id"])
