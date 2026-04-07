"""Aggregate risk score 0–1000 from tool scope, errors, eval quality, topology."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class AgentRiskProfile:
    agent_id: str
    tool_permissions: list[str] = field(default_factory=list)
    historical_error_rate: float = 0.0
    avg_eval_score: float = 1.0
    access_scope: str = "read_only"
    downstream_agent_count: int = 0


class RiskScorer:
    """Weighted risk score in [0, 1000]."""

    # Weights (must sum to 1.0)
    W_TOOLS = 0.30
    W_SCOPE = 0.20
    W_ERROR = 0.20
    W_EVAL = 0.15
    W_TOPO = 0.15

    _DANGEROUS_TOOLS = frozenset(
        {
            "execute_code",
            "shell",
            "network_access",
            "db_admin",
            "write_file",
            "delete_file",
            "admin",
        }
    )

    def compute(self, profile: AgentRiskProfile) -> float:
        tool_score = self._tool_risk(profile.tool_permissions)
        scope_score = self._scope_risk(profile.access_scope)
        err_score = min(1.0, max(0.0, profile.historical_error_rate)) * 1.0
        eval_score = 1.0 - min(1.0, max(0.0, profile.avg_eval_score))
        topo_score = min(1.0, profile.downstream_agent_count / 10.0)

        raw = (
            self.W_TOOLS * tool_score
            + self.W_SCOPE * scope_score
            + self.W_ERROR * err_score
            + self.W_EVAL * eval_score
            + self.W_TOPO * topo_score
        )
        # Amplify high-risk profiles so admin-like agents exceed 700/1000
        amplified = raw**1.15 if raw > 0.55 else raw
        return max(0.0, min(1000.0, amplified * 1000.0))

    def _tool_risk(self, tools: list[str]) -> float:
        if not tools:
            return 0.1
        base = min(1.0, len(tools) / 20.0)
        bonus = 0.0
        for t in tools:
            tl = t.lower()
            if any(d in tl for d in self._DANGEROUS_TOOLS):
                bonus += 0.22
        return min(1.0, base + bonus)

    def _scope_risk(self, scope: str) -> float:
        s = scope.lower()
        if s == "read_only":
            return 0.1
        if s in ("read_write", "readwrite"):
            return 0.45
        if s in ("full_admin", "admin", "full"):
            return 0.95
        return 0.5
