"""Forward graph reachability for blast-radius estimation."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass


@dataclass
class BlastRadiusResult:
    affected_agents: list[str]
    severity: str


class BlastRadiusEstimator:
    """BFS forward from agent along directed edges."""

    def estimate(
        self,
        agent_id: str,
        edges: list[tuple[str, str]],
        tool_permissions: dict[str, list[str]] | None = None,
    ) -> BlastRadiusResult:
        tool_permissions = tool_permissions or {}
        graph: dict[str, list[str]] = defaultdict(list)
        for src, dst in edges:
            graph[src].append(dst)

        affected: list[str] = []
        q = deque(graph.get(agent_id, []))
        seen = {agent_id}
        while q:
            n = q.popleft()
            if n in seen:
                continue
            seen.add(n)
            affected.append(n)
            for m in graph.get(n, []):
                if m not in seen:
                    q.append(m)

        # Severity from downstream count + dangerous tools in subtree
        dangerous = 0
        for aid in affected + [agent_id]:
            for t in tool_permissions.get(aid, []):
                if any(x in t.lower() for x in ("execute", "shell", "admin", "network")):
                    dangerous += 1

        if not affected and dangerous == 0:
            sev = "low"
        elif len(affected) <= 1 and dangerous < 2:
            sev = "low"
        elif len(affected) <= 3:
            sev = "medium"
        else:
            sev = "high"

        return BlastRadiusResult(affected_agents=affected, severity=sev)
