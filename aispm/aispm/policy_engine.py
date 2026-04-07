"""Configurable AISPM policies."""

from __future__ import annotations

from dataclasses import dataclass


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
    reason: str | None = None


class PolicyEngine:
    def __init__(self) -> None:
        self._policies: list[Policy] = []

    def add_policy(self, policy: Policy) -> None:
        self._policies.append(policy)

    def evaluate(
        self,
        agent_id: str,
        risk_score: float,
        *,
        tool_permission_count: int | None = None,
        access_scope: str | None = None,
    ) -> PolicyDecision:
        """Apply policies in order; first matching violation wins.

        For each policy, a violation is any of:
        - ``risk_score`` strictly greater than ``max_risk_score``
        - ``tool_permission_count`` greater than ``max_tool_permissions`` (when set)
        - ``access_scope`` not in ``allowed_scopes`` (when ``allowed_scopes`` is non-empty)
        """
        _ = agent_id  # reserved for future per-agent allowlists
        scope_norm = (access_scope or "read_only").strip().lower()

        for p in self._policies:
            if risk_score > p.max_risk_score:
                return PolicyDecision(
                    action=p.action,
                    policy_name=p.name,
                    reason="risk_threshold",
                )

            if p.max_tool_permissions is not None and tool_permission_count is not None:
                if tool_permission_count > p.max_tool_permissions:
                    return PolicyDecision(
                        action=p.action,
                        policy_name=p.name,
                        reason="tool_permissions",
                    )

            if p.allowed_scopes:
                allowed = {s.strip().lower() for s in p.allowed_scopes if s and str(s).strip()}
                if allowed and scope_norm not in allowed:
                    return PolicyDecision(
                        action=p.action,
                        policy_name=p.name,
                        reason="scope_denied",
                    )

        return PolicyDecision(action="allow", policy_name=None, reason=None)
