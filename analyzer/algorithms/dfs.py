from __future__ import annotations

from collections import defaultdict


def detect_cycles(edges: list[tuple[str, str]]) -> list[list[str]]:
    """
    DFS cycle detection on directed graph.
    Returns list of cycle paths (each path is a list of agent_ids).
    Complexity: O(V+E) per call.
    """
    graph: dict[str, list[str]] = defaultdict(list)
    for src, dst in edges:
        graph[src].append(dst)

    visited: set[str] = set()
    rec_stack: set[str] = set()
    cycles: list[list[str]] = []
    path: list[str] = []

    def dfs(node: str) -> None:
        visited.add(node)
        rec_stack.add(node)
        path.append(node)
        for neighbor in graph[node]:
            if neighbor not in visited:
                dfs(neighbor)
            elif neighbor in rec_stack:
                cycle_start = path.index(neighbor)
                cycles.append(path[cycle_start:] + [neighbor])
        path.pop()
        rec_stack.discard(node)

    for node in {n for edge in edges for n in edge}:
        if node not in visited:
            dfs(node)

    return cycles
