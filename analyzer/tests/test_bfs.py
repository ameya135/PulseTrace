from analyzer.algorithms.bfs import find_cascade_root


def test_direct_failure_returns_self() -> None:
    edges = [("a", "b"), ("b", "c")]
    failed_agent = "a"
    root = find_cascade_root(edges, failed_agent)
    assert root == "a"


def test_cascade_traces_back_to_originator() -> None:
    edges = [("a", "b"), ("b", "c")]
    root, path = find_cascade_root(edges, "c", return_path=True)
    assert root == "a"
    assert path == ["a", "b", "c"]


def test_no_predecessors_for_isolated_node() -> None:
    root = find_cascade_root([("x", "y")], "z")
    assert root == "z"
