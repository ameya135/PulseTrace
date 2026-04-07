"""Configurable AISPM policies."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Policy:
    name: str
    max_risk_score: float
    action: str = "halt"  # allow | warn | halt | reroute
    max_tool_permissions: int | None = None
    allowed_scopes: list[str] | None = None


@dataclass
class PolicyDecision:
    action: str
    policy_name: str | None


class PolicyEngine:
    def __init__(self) -> None:
        self._policies: list[Policy] = []

    def add_policy(self, policy: Policy) -> None:
        self._policies.append(policy)

    def evaluate(self, agent_id: str, risk_score: float) -> PolicyDecision:
        for p in self._policies:
            if risk_score > p.max_risk_score:
                return PolicyDecision(action=p.action, policy_name=p.name)
        return PolicyDecision(action="allow", policy_name=None)
