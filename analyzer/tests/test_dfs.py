from analyzer.algorithms.dfs import detect_cycles


class TestDFSCycleDetection:
    def test_no_cycle_in_linear_graph(self) -> None:
        edges = [("a", "b"), ("b", "c")]
        cycles = detect_cycles(edges)
        assert cycles == []

    def test_simple_cycle_detected(self) -> None:
        edges = [("a", "b"), ("b", "c"), ("c", "a")]
        cycles = detect_cycles(edges)
        assert len(cycles) == 1
        assert set(cycles[0]) == {"a", "b", "c"}

    def test_self_loop_detected(self) -> None:
        edges = [("a", "a")]
        cycles = detect_cycles(edges)
        assert len(cycles) == 1

    def test_multiple_cycles_detected(self) -> None:
        edges = [("a", "b"), ("b", "a"), ("c", "d"), ("d", "c")]
        cycles = detect_cycles(edges)
        assert len(cycles) >= 2

    def test_empty_graph_no_cycles(self) -> None:
        assert detect_cycles([]) == []

    def test_cycle_path_is_agent_id_list(self) -> None:
        edges = [("planner", "executor"), ("executor", "planner")]
        cycles = detect_cycles(edges)
        assert isinstance(cycles[0], list)
        assert all(isinstance(n, str) for n in cycles[0])
