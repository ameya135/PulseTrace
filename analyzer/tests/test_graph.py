from __future__ import annotations

from uuid import uuid4

import pytest

from analyzer.graph import GraphBuilder


class _FakeStorage:
    def __init__(self) -> None:
        self.snapshots: list[dict[str, object]] = []
        self.scores: dict[str, dict[str, float]] = {}

    async def write_agent_graph_snapshot(
        self,
        *,
        session_id: object,
        trace_id: object,
        nodes: list[dict[str, object]],
        edges: list[dict[str, object]],
        has_cycle: bool,
        cycle_paths: list[list[str]],
    ) -> None:
        self.snapshots.append(
            {
                "session_id": session_id,
                "trace_id": trace_id,
                "nodes": nodes,
                "edges": edges,
                "has_cycle": has_cycle,
                "cycle_paths": cycle_paths,
            }
        )

    async def get_agent_evaluation_scores(self, trace_id: object) -> dict[str, dict[str, float]]:
        return self.scores


@pytest.mark.asyncio
async def test_subagent_invocation_event_creates_tool_call_edge() -> None:
    storage = _FakeStorage()
    builder = GraphBuilder(storage=storage)  # type: ignore[arg-type]
    session_id = uuid4()
    trace_id = uuid4()

    await builder._process_event_locked(
        {
            "session_id": str(session_id),
            "agent_id": "top_supervisor",
            "event_type": "subagent_invocation",
            "target_agent_id": "research_lead",
            "trace_id": trace_id.hex,
        }
    )

    assert storage.snapshots
    edges = storage.snapshots[-1]["edges"]
    assert edges == [
        {
            "from_agent": "top_supervisor",
            "to_agent": "research_lead",
            "edge_type": "tool_call",
            "traversal_count": 1,
        }
    ]


@pytest.mark.asyncio
async def test_graph_snapshot_includes_agent_evaluation_scores() -> None:
    storage = _FakeStorage()
    builder = GraphBuilder(storage=storage)  # type: ignore[arg-type]
    trace_id = uuid4()
    session_id = uuid4()
    storage.scores = {"planner": {"quality_regression": 0.72}}
    builder._trace_session[str(trace_id)] = session_id
    builder._trace_node_meta[str(trace_id)]["planner"].update(
        {
            "agent_name": "Planner",
            "framework": "langgraph",
            "span_count": 2,
            "total_cost_usd": 0.1,
        }
    )

    await builder._persist_graph_snapshot(str(trace_id))

    nodes = storage.snapshots[-1]["nodes"]
    assert nodes[0]["evaluation_scores"] == {"quality_regression": 0.72}
