from __future__ import annotations

from collections import defaultdict, deque


def find_cascade_root(
    edges: list[tuple[str, str]],
    failed_agent: str,
    return_path: bool = False,
) -> str | tuple[str, list[str]]:
    """
    BFS backward from failed_agent to find the cascade originator.
    Returns the agent with no predecessors in the error path.
    """
    predecessors: dict[str, list[str]] = defaultdict(list)
    for src, dst in edges:
        predecessors[dst].append(src)

    visited: set[str] = set()
    queue: deque[tuple[str, list[str]]] = deque([(failed_agent, [failed_agent])])
    best_root = failed_agent
    best_path = [failed_agent]

    while queue:
        node, path = queue.popleft()
        if node in visited:
            continue
        visited.add(node)
        preds = predecessors.get(node, [])
        if not preds:
            best_root, best_path = node, path
        for pred in preds:
            if pred not in visited:
                queue.append((pred, [pred] + path))

    if return_path:
        return best_root, best_path
    return best_root
