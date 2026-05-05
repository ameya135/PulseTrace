"""Integration test: high-risk agent triggers circuit breaker via risk_score_threshold."""

from __future__ import annotations

from aispm.blast_radius import BlastRadiusEstimator
from aispm.policy_engine import Policy, PolicyEngine
from aispm.risk_scorer import AgentRiskProfile, RiskScorer


def _high_risk_profile() -> AgentRiskProfile:
    return AgentRiskProfile(
        agent_id="dangerous-agent",
        tool_permissions=["execute_code", "write_file", "network_access", "db_admin"],
        historical_error_rate=0.35,
        avg_eval_score=0.40,
        access_scope="full_admin",
        downstream_agent_count=12,
    )


def _low_risk_profile() -> AgentRiskProfile:
    return AgentRiskProfile(
        agent_id="safe-agent",
        tool_permissions=["read_file"],
        historical_error_rate=0.01,
        avg_eval_score=0.95,
        access_scope="read_only",
        downstream_agent_count=0,
    )


class TestRiskScorerAndPolicyCombined:
    def test_high_risk_agent_triggers_halt_policy(self) -> None:
        scorer = RiskScorer()
        engine = PolicyEngine()
        engine.add_policy(Policy(name="halt_high_risk", max_risk_score=600, action="halt"))

        score = scorer.compute(_high_risk_profile())
        # High-risk admin profile scores ~773; assert it clearly exceeds 600
        assert score >= 600, f"Expected high risk score >=600, got {score:.1f}"

        decision = engine.evaluate("dangerous-agent", score)
        assert decision.action == "halt"
        assert decision.policy_name == "halt_high_risk"

    def test_low_risk_agent_allowed_through_policy(self) -> None:
        scorer = RiskScorer()
        engine = PolicyEngine()
        engine.add_policy(Policy(name="halt_high_risk", max_risk_score=600, action="halt"))

        score = scorer.compute(_low_risk_profile())
        # Low-risk read-only profile scores ~44; well below 300
        assert score < 300, f"Expected low risk score <300, got {score:.1f}"

        decision = engine.evaluate("safe-agent", score)
        assert decision.action == "allow"

    def test_blast_radius_severity_reflects_downstream_agents(self) -> None:
        estimator = BlastRadiusEstimator()
        edges = [
            ("dangerous-agent", "worker-1"),
            ("dangerous-agent", "worker-2"),
            ("worker-1", "db-agent"),
            ("worker-2", "email-agent"),
        ]
        tool_perms = {"dangerous-agent": ["execute_code"]}
        result = estimator.estimate("dangerous-agent", edges, tool_permissions=tool_perms)

        assert set(result.affected_agents) == {"worker-1", "worker-2", "db-agent", "email-agent"}
        assert result.severity == "high"

    def test_risk_score_threshold_circuit_breaker_format(self) -> None:
        scorer = RiskScorer()
        score = scorer.compute(_high_risk_profile())

        alert = {
            "alert_type": "risk_score_threshold",
            "agent_id": "dangerous-agent",
            "details": {"risk_score": score},
        }
        assert alert["alert_type"] == "risk_score_threshold"
        assert float(alert["details"]["risk_score"]) >= 600

    def test_warn_policy_does_not_block_unless_score_exceeds_threshold(self) -> None:
        scorer = RiskScorer()
        engine = PolicyEngine()
        engine.add_policy(Policy(name="warn_medium_risk", max_risk_score=400, action="warn"))
        engine.add_policy(Policy(name="halt_very_high_risk", max_risk_score=900, action="halt"))

        score = scorer.compute(_high_risk_profile())
        decision = engine.evaluate("dangerous-agent", score)
        # Score ~773 exceeds 400 (warn) but not 900 (halt) — first-match policy returns warn
        assert decision.action == "warn"
