from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from typing import Any

from analyzer.algorithms.bfs import find_cascade_root
from analyzer.algorithms.dfs import detect_cycles
from analyzer.algorithms.fsm import SessionFSM, SessionState
from analyzer.algorithms.sha256 import compute_state_hash, detect_stall

logger = logging.getLogger(__name__)


class GraphBuilder:
    """
    In-memory agent graph builder.
    Processes spans and events, runs anomaly detection algorithms.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        # session_id -> list of (src, dst) edges
        self._edges: dict[str, list[tuple[str, str]]] = defaultdict(list)
        # session_id -> SessionFSM
        self._fsms: dict[str, SessionFSM] = defaultdict(SessionFSM)
        # agent_id -> list of recent state hashes
        self._state_hashes: dict[str, list[str]] = defaultdict(list)
        # trace_id -> list of (agent_id, failed) tuples
        self._agent_errors: dict[str, list[str]] = defaultdict(list)

    async def process_span(self, data: dict[str, str]) -> None:
        """Process a raw span message from pt:stream:spans."""
        try:
            span = json.loads(data.get("data", "{}"))
        except json.JSONDecodeError:
            logger.warning("Failed to parse span data")
            return

        async with self._lock:
            await self._process_span_locked(span)

    async def _process_span_locked(self, span: dict[str, Any]) -> None:
        session_id = self._get_attr(span, "pt.session.id") or span.get("session_id", "")
        agent_id = self._get_attr(span, "pt.agent.id") or span.get("agent_id", "")
        trace_id = span.get("traceId", "")
        status = span.get("status", "ok")

        if not session_id or not agent_id:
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

        # Track errors for cascade detection
        if status == "error":
            self._agent_errors[trace_id].append(agent_id)
            edges = self._edges.get(session_id, [])
            if edges and agent_id:
                root = find_cascade_root(edges, agent_id)
                if root != agent_id:
                    logger.warning(
                        "Cascade failure in trace %s: root=%s failed=%s",
                        trace_id,
                        root,
                        agent_id,
                    )
            fsm.on_quality_drop()

    async def process_event(self, data: dict[str, str]) -> None:
        """Process a lifecycle event from pt:stream:events."""
        try:
            event = json.loads(data.get("data", "{}"))
        except json.JSONDecodeError:
            return

        async with self._lock:
            await self._process_event_locked(event)

    async def _process_event_locked(self, event: dict[str, Any]) -> None:
        session_id = event.get("session_id", "")
        agent_id = event.get("agent_id", "")
        event_type = event.get("event_type", "")
        target_agent_id = event.get("target_agent_id")

        if event_type == "handoff" and target_agent_id:
            self._edges[session_id].append((agent_id, target_agent_id))
            # Check for cycles
            cycles = detect_cycles(self._edges[session_id])
            if cycles:
                logger.warning("Loop detected in session %s: %s", session_id, cycles)
                self._fsms[session_id].on_quality_drop()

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
