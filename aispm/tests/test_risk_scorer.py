from aispm.risk_scorer import AgentRiskProfile, RiskScorer


class TestRiskScorer:
    def test_low_risk_agent_scores_under_300(self) -> None:
        scorer = RiskScorer()
        profile = AgentRiskProfile(
            agent_id="reader",
            tool_permissions=["read_file"],
            historical_error_rate=0.01,
            avg_eval_score=0.95,
            access_scope="read_only",
        )
        score = scorer.compute(profile)
        assert 0 <= score <= 300

    def test_high_risk_agent_scores_above_700(self) -> None:
        scorer = RiskScorer()
        profile = AgentRiskProfile(
            agent_id="admin",
            tool_permissions=[
                "execute_code",
                "write_file",
                "network_access",
                "db_admin",
            ],
            historical_error_rate=0.3,
            avg_eval_score=0.4,
            access_scope="full_admin",
            downstream_agent_count=12,
        )
        score = scorer.compute(profile)
        assert score >= 700

    def test_score_is_bounded_0_to_1000(self) -> None:
        scorer = RiskScorer()
        profile = AgentRiskProfile(
            agent_id="x",
            tool_permissions=["a"] * 50,
            historical_error_rate=1.0,
            avg_eval_score=0.0,
            access_scope="full_admin",
            downstream_agent_count=20,
        )
        score = scorer.compute(profile)
        assert 0 <= score <= 1000
