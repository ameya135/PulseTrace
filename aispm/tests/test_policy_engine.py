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

    def test_policy_blocks_excess_tool_permissions(self) -> None:
        engine = PolicyEngine()
        engine.add_policy(
            Policy(
                name="limit_tools",
                max_risk_score=1000,
                action="warn",
                max_tool_permissions=3,
            )
        )
        decision = engine.evaluate(
            "agent-1",
            risk_score=100,
            tool_permission_count=10,
        )
        assert decision.action == "warn"
        assert decision.reason == "tool_permissions"

    def test_policy_blocks_disallowed_scope(self) -> None:
        engine = PolicyEngine()
        engine.add_policy(
            Policy(
                name="scope_lock",
                max_risk_score=1000,
                action="halt",
                allowed_scopes=["read_only", "read_write"],
            )
        )
        decision = engine.evaluate(
            "agent-1",
            risk_score=50,
            access_scope="full_admin",
        )
        assert decision.action == "halt"
        assert decision.reason == "scope_denied"

    def test_policy_allows_matching_scope(self) -> None:
        engine = PolicyEngine()
        engine.add_policy(
            Policy(
                name="scope_lock",
                max_risk_score=1000,
                action="halt",
                allowed_scopes=["read_only"],
            )
        )
        decision = engine.evaluate(
            "agent-1",
            risk_score=50,
            access_scope="read_only",
        )
        assert decision.action == "allow"
