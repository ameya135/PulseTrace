from aispm.policy_engine import Policy, PolicyEngine


class TestPolicyEngine:
    def test_policy_blocks_high_risk_agent(self) -> None:
        engine = PolicyEngine()
        engine.add_policy(
            Policy(
                name="block_high_risk",
                max_risk_score=500,
                action="halt",
            )
        )
        decision = engine.evaluate(agent_id="admin", risk_score=750)
        assert decision.action == "halt"
        assert decision.policy_name == "block_high_risk"

    def test_policy_allows_low_risk_agent(self) -> None:
        engine = PolicyEngine()
        engine.add_policy(
            Policy(
                name="block_high_risk",
                max_risk_score=500,
                action="halt",
            )
        )
        decision = engine.evaluate(agent_id="reader", risk_score=200)
        assert decision.action == "allow"
