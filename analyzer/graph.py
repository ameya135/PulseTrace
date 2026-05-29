from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from analyzer.algorithms.bfs import find_cascade_root
from analyzer.algorithms.dfs import detect_cycles
from analyzer.algorithms.fsm import SessionFSM, SessionState
from analyzer.algorithms.sha256 import compute_state_hash, detect_stall
from analyzer.otlp_parse import (
    normalize_trace_key,
    parse_otlp_span_to_row,
    synthetic_session_id_from_trace,
)

if TYPE_CHECKING:
    from analyzer.storage import GraphStorage

logger = logging.getLogger(__name__)


class GraphBuilder:
    """
    In-memory agent graph builder.

    Processes spans and events, runs anomaly detection algorithms, persists to TimescaleDB when
    storage is set.
    """

    def __init__(
        self,
        storage: GraphStorage | None = None,
        redis_client: Any = None,
    ) -> None:
        self._storage = storage
        self._redis = redis_client
        self._lock = asyncio.Lock()
        self._cycle_alerted: set[str] = set()
        # session_id -> list of (src, dst) edges
        self._edges: dict[str, list[tuple[str, str]]] = defaultdict(list)
        # trace_key (str(UUID)) -> topology edges for this trace
        self._edges_by_trace: dict[str, list[tuple[str, str]]] = defaultdict(list)
        # trace_key (str(UUID)) -> interaction edges with explicit edge type
        self._edge_records_by_trace: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
        # session_id -> SessionFSM
        self._fsms: dict[str, SessionFSM] = defaultdict(SessionFSM)
        # agent_id -> list of recent state hashes
        self._state_hashes: dict[str, list[str]] = defaultdict(list)
        # trace_id (raw) -> list of (agent_id, failed) tuples
        self._agent_errors: dict[str, list[str]] = defaultdict(list)
        # trace_key -> workflow_traces.start_time (first span)
        self._trace_workflow_start: dict[str, Any] = {}
        # trace_key -> set of agent ids
        self._trace_agents: dict[str, set[str]] = defaultdict(set)
        # trace_key -> agent_id -> metadata for dashboard graph nodes
        self._trace_node_meta: dict[str, dict[str, dict[str, Any]]] = defaultdict(
            lambda: defaultdict(
                lambda: {
                    "span_count": 0,
                    "agent_name": "",
                    "framework": "unknown",
                    "total_cost_usd": 0.0,
                }
            )
        )
        # trace_key -> workflow display name (first span agent_name)
        self._trace_workflow_name: dict[str, str] = {}
        # trace_key -> session UUID
        self._trace_session: dict[str, Any] = {}

    async def process_span(self, data: dict[str, str]) -> None:
        """Process a raw span message from pt:stream:spans."""
        try:
            span = json.loads(data.get("data", "{}"))
        except json.JSONDecodeError:
            logger.warning("Failed to parse span data")
            return

        row = parse_otlp_span_to_row(span) if self._storage else None

        async with self._lock:
            await self._process_span_locked(span, row)

    async def _process_span_locked(
        self,
        span: dict[str, Any],
        row: dict[str, Any] | None,
    ) -> None:
        session_id = self._get_attr(span, "pt.session.id") or span.get("session_id", "")
        agent_id = self._get_attr(span, "pt.agent.id") or span.get("agent_id", "")
        trace_id_raw = span.get("traceId", "")
        trace_key = normalize_trace_key(trace_id_raw)
        status = "error" if self._otlp_status_error(span) else "ok"

        if not session_id and trace_key:
            try:
                sid_u = UUID(trace_key)
                session_id = str(synthetic_session_id_from_trace(sid_u))
            except ValueError:
                pass
        if not agent_id:
            name = str(span.get("name", ""))
            agent_id = name.rsplit(".", 1)[0] if "." in name else (name or "unknown")

        if not session_id or not agent_id:
            logger.warning(
                "Skipping span: missing session_id or agent_id after fallback trace=%s span=%s",
                trace_id_raw,
                span.get("spanId"),
            )
            return

        # Track state hashes for stall detection
        state_hash = compute_state_hash(
            {
                "agent_id": agent_id,
                "op": span.get("name", ""),
                "output": json.dumps(span.get("output_payload", "")),
            }
        )
        self._state_hashes[agent_id].append(state_hash)

        # Detect stall
        fsm = self._fsms[session_id]
        if detect_stall(self._state_hashes[agent_id]):
            logger.warning("Stall detected for agent %s in session %s", agent_id, session_id)
            fsm.on_stall_detected()

        if self._redis and session_id:
            try:
                await self._redis.zadd(
                    f"pt:session:{session_id}:hashes",
                    {state_hash: time.time()},
                )
                await self._redis.zremrangebyrank(f"pt:session:{session_id}:hashes", 0, -1001)
                await self._redis.hset(
                    f"pt:session:{session_id}:stats",
                    mapping={
                        "last_agent_id": agent_id,
                        "last_hash": state_hash,
                        "updated_ts": str(time.time()),
                    },
                )
            except Exception:
                logger.debug("Redis session state update failed", exc_info=True)

        # Track errors for cascade detection
        if status == "error":
            self._agent_errors[str(trace_id_raw)].append(agent_id)
            edges = self._edges.get(session_id, [])
            if edges and agent_id:
                root = find_cascade_root(edges, agent_id)
                if root != agent_id:
                    logger.warning(
                        "Cascade failure in trace %s: root=%s failed=%s",
                        trace_id_raw,
                        root,
                        agent_id,
                    )
            fsm.on_quality_drop()

        if self._storage and row and trace_key:
            inserted = await self._storage.write_span_row(row)
            if inserted:
                await self._persist_workflow_for_span(trace_key, row)
                await self._persist_graph_snapshot(trace_key)

    def _otlp_status_error(self, span: dict[str, Any]) -> bool:
        st = span.get("status")
        if isinstance(st, dict):
            return int(st.get("code", 1)) == 2
        if isinstance(st, int):
            return st == 2
        return False

    async def _persist_workflow_for_span(self, trace_key: str, row: dict[str, Any]) -> None:
        assert self._storage is not None
        tid = row["trace_id"]
        sid = row["session_id"]
        self._trace_session[trace_key] = sid

        self._trace_agents[trace_key].add(row["agent_id"])
        meta = self._trace_node_meta[trace_key][row["agent_id"]]
        meta["span_count"] = int(meta["span_count"]) + 1
        meta["agent_name"] = row["agent_name"]
        meta["framework"] = row["framework"]
        meta["total_cost_usd"] = float(meta["total_cost_usd"]) + float(row.get("cost_usd") or 0.0)

        if trace_key not in self._trace_workflow_name:
            self._trace_workflow_name[trace_key] = row["agent_name"]

        cost_delta = float(row.get("cost_usd") or 0.0)
        in_d = int(row.get("input_tokens") or 0)
        out_d = int(row.get("output_tokens") or 0)
        wf_status = "failed" if row.get("status") == "error" else "completed"
        end_t = row.get("end_time")
        start_t = row["start_time"]

        if trace_key not in self._trace_workflow_start:
            self._trace_workflow_start[trace_key] = start_t
            duration_ms = None
            if end_t is not None:
                duration_ms = (end_t - start_t).total_seconds() * 1000.0
            await self._storage.insert_workflow_trace(
                trace_id=tid,
                session_id=sid,
                workflow_name=self._trace_workflow_name.get(trace_key),
                start_time=start_t,
                end_time=end_t,
                duration_ms=duration_ms,
                total_cost_usd=cost_delta,
                total_input_tokens=in_d,
                total_output_tokens=out_d,
                agent_count=len(self._trace_agents[trace_key]),
                span_count=1,
                status=wf_status,
            )
        else:
            wf_start = self._trace_workflow_start[trace_key]
            update_duration_ms: float | None = None
            if end_t is not None:
                update_duration_ms = (end_t - wf_start).total_seconds() * 1000.0
            await self._storage.update_workflow_trace(
                trace_id=tid,
                workflow_start_time=wf_start,
                end_time=end_t,
                duration_ms=update_duration_ms,
                cost_delta=cost_delta,
                input_tokens_delta=in_d,
                output_tokens_delta=out_d,
                agent_count=len(self._trace_agents[trace_key]),
                span_count_delta=1,
                status=wf_status,
            )

    async def _persist_graph_snapshot(self, trace_key: str) -> None:
        assert self._storage is not None
        sid = self._trace_session.get(trace_key)
        if sid is None:
            return
        trace_uuid = UUID(trace_key)
        evaluation_scores: dict[str, dict[str, float]] = {}
        if hasattr(self._storage, "get_agent_evaluation_scores"):
            try:
                evaluation_scores = await self._storage.get_agent_evaluation_scores(trace_uuid)
            except Exception:
                logger.debug("Evaluation score lookup failed for graph snapshot", exc_info=True)

        nodes: list[dict[str, Any]] = []
        for aid, meta in self._trace_node_meta[trace_key].items():
            nodes.append(
                {
                    "agent_id": aid,
                    "agent_name": meta["agent_name"],
                    "framework": meta["framework"],
                    "total_cost_usd": meta["total_cost_usd"],
                    "span_count": meta["span_count"],
                    "evaluation_scores": evaluation_scores.get(aid, {}),
                }
            )

        edge_list = self._edges_by_trace[trace_key]
        edge_records = self._edge_records_by_trace[trace_key]
        ec: dict[tuple[str, str, str], int] = defaultdict(int)
        for a, b, edge_type in edge_records:
            ec[(a, b, edge_type)] += 1
        edges_json = []
        for (a, b, edge_type), count in ec.items():
            edge_row: dict[str, Any] = {
                "from_agent": a,
                "to_agent": b,
                "edge_type": edge_type,
                "traversal_count": count,
            }
            if edge_type == "handoff":
                edge_row["handoff_count"] = count
            edges_json.append(edge_row)

        cycles = detect_cycles(edge_list) if edge_list else []
        has_cycle = bool(cycles)
        cycle_paths = [[str(x) for x in c] for c in cycles] if cycles else []

        await self._storage.write_agent_graph_snapshot(
            session_id=sid,
            trace_id=trace_uuid,
            nodes=nodes,
            edges=edges_json,
            has_cycle=has_cycle,
            cycle_paths=cycle_paths,
        )

        graph_payload: dict[str, Any] = {
            "nodes": nodes,
            "edges": edges_json,
            "has_cycle": has_cycle,
            "cycle_paths": cycle_paths,
        }
        if self._redis:
            try:
                await self._redis.set(
                    f"pt:graph:{sid}",
                    json.dumps(graph_payload),
                    ex=86400,
                )
            except Exception:
                logger.debug("Redis graph key publish failed", exc_info=True)

        if has_cycle and trace_key not in self._cycle_alerted:
            self._cycle_alerted.add(trace_key)
            msg = f"Directed cycle in agent graph ({len(cycle_paths)} path(s))"
            alert_body: dict[str, Any] = {
                "alert_id": str(uuid4()),
                "session_id": str(sid),
                "trace_id": str(trace_uuid),
                "alert_type": "loop_detected",
                "severity": "critical",
                "message": msg,
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "resolved": False,
                "llm_free": True,
            }
            try:
                if self._storage:
                    aid = await self._storage.insert_operational_alert(  # type: ignore[assignment]
                        session_id=sid,
                        trace_id=trace_uuid,
                        alert_type="loop_detected",
                        severity="critical",
                        message=msg,
                        source="analyzer",
                        payload={"cycle_paths": cycle_paths},
                        llm_free=True,
                    )
                    alert_body["alert_id"] = str(aid)
                if self._redis:
                    await self._redis.xadd(
                        "pt:stream:alerts",
                        {"data": json.dumps(alert_body)},
                        maxlen=100_000,
                        approximate=True,
                    )
            except Exception:
                logger.warning("Failed to emit loop operational alert", exc_info=True)

    async def process_event(self, data: dict[str, str]) -> None:
        """Process a lifecycle event from pt:stream:events."""
        try:
            event = json.loads(data.get("data", "{}"))
        except json.JSONDecodeError:
            return

        async with self._lock:
            await self._process_event_locked(event)

    async def _process_event_locked(self, event: dict[str, Any]) -> None:
        session_id = str(event.get("session_id", "") or "")
        agent_id = str(event.get("agent_id", "") or "")
        event_type = str(event.get("event_type", "") or "")
        target_agent_id = event.get("target_agent_id")
        trace_key = normalize_trace_key(event.get("trace_id"))

        if event_type in {"handoff", "subagent_invocation"} and target_agent_id:
            edge_type = "handoff" if event_type == "handoff" else "tool_call"
            self._edges[session_id].append((agent_id, str(target_agent_id)))
            if trace_key:
                self._edges_by_trace[trace_key].append((agent_id, str(target_agent_id)))
                self._edge_records_by_trace[trace_key].append(
                    (agent_id, str(target_agent_id), edge_type)
                )
            cycles = detect_cycles(self._edges[session_id])
            if cycles:
                logger.warning("Loop detected in session %s: %s", session_id, cycles)
                self._fsms[session_id].on_quality_drop()

        if self._storage and trace_key and session_id:
            sid_u = self._coerce_session_uuid(session_id)
            if sid_u:
                self._trace_session[trace_key] = sid_u
                await self._persist_graph_snapshot(trace_key)

    def _coerce_session_uuid(self, session_id: str) -> UUID | None:
        try:
            return UUID(session_id.strip())
        except ValueError:
            return None

    def _get_attr(self, span: dict[str, Any], key: str) -> str | None:
        attrs = span.get("attributes", [])
        if not isinstance(attrs, list):
            return None
        for attr in attrs:
            if isinstance(attr, dict) and attr.get("key") == key:
                val = attr.get("value", {})
                if isinstance(val, dict):
                    return val.get("stringValue")
        return None

    def get_session_state(self, session_id: str) -> SessionState:
        return self._fsms[session_id].state
