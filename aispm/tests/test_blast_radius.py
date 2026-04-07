from aispm.blast_radius import BlastRadiusEstimator


class TestBlastRadius:
    def test_leaf_agent_has_small_blast_radius(self) -> None:
        estimator = BlastRadiusEstimator()
        edges = [("a", "b"), ("b", "c")]
        radius = estimator.estimate("c", edges, tool_permissions={"c": ["read_file"]})
        assert radius.affected_agents == []
        assert radius.severity == "low"

    def test_root_agent_has_large_blast_radius(self) -> None:
        estimator = BlastRadiusEstimator()
        edges = [("a", "b"), ("a", "c"), ("b", "d")]
        radius = estimator.estimate("a", edges, tool_permissions={"a": ["execute_code"]})
        assert set(radius.affected_agents) == {"b", "c", "d"}
        assert radius.severity in ("medium", "high")
