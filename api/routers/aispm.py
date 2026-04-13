"""AISPM — risk scores, blast radius, and policy CRUD (in-memory policies)."""

from __future__ import annotations

import json
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from aispm.blast_radius import BlastRadiusEstimator
from aispm.policy_engine import Policy, PolicyEngine
from aispm.risk_scorer import AgentRiskProfile, RiskScorer
from api.db import get_db
from api.rbac import require_at_least

router = APIRouter(
    tags=["aispm"],
    dependencies=[Depends(require_at_least("member"))],
)

_risk_scorer = RiskScorer()
_blast = BlastRadiusEstimator()
_policy_engine = PolicyEngine()


async def refresh_policy_engine(db: AsyncSession) -> None:
    """Rebuild in-memory policy engine from ``aispm_policies`` table."""
    global _policy_engine
    r = await db.execute(
        text("""
            SELECT policy_id::text AS policy_id, name, max_risk_score, action,
                   max_tool_permissions, allowed_scopes
            FROM aispm_policies
            ORDER BY name
        """)
    )
    eng = PolicyEngine()
    for row in r.mappings():
        scopes = row["allowed_scopes"]
        if isinstance(scopes, str):
            scopes = json.loads(scopes) if scopes else None
        eng.add_policy(
            Policy(
                name=str(row["name"]),
                max_risk_score=float(row["max_risk_score"]),
                action=str(row["action"]),
                max_tool_permissions=row["max_tool_permissions"],
                allowed_scopes=list(scopes) if isinstance(scopes, list) else scopes,
            )
        )
    _policy_engine = eng


class PolicyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    max_risk_score: float = Field(ge=0.0, le=1000.0)
    action: Literal["allow", "warn", "halt", "reroute"] = "halt"
    max_tool_permissions: int | None = Field(default=None, ge=0, le=500)
    allowed_scopes: list[str] | None = None


def _parse_edges(raw: object) -> list[tuple[str, str]]:
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, list):
        return []
    out: list[tuple[str, str]] = []
    for e in raw:
        if not isinstance(e, dict):
            continue
        fa = e.get("from_agent") or e.get("from")
        ta = e.get("to_agent") or e.get("to")
        if isinstance(fa, str) and isinstance(ta, str):
            out.append((fa, ta))
    return out


def _downstream_count(agent_id: str, edges: list[tuple[str, str]]) -> int:
    return sum(1 for a, _ in edges if a == agent_id)


async def _aggregate_span_tool_rows(db: AsyncSession) -> dict[str, list[str]]:
    r = await db.execute(
        text("""
            SELECT agent_id, operation_type
            FROM spans
            WHERE operation_type IS NOT NULL
        """)
    )
    by_agent: dict[str, list[str]] = {}
    for row in r.mappings():
        aid = str(row["agent_id"])
        op = str(row["operation_type"])
        by_agent.setdefault(aid, []).append(op)
    return by_agent


async def _latest_graph_edges(db: AsyncSession) -> list[tuple[str, str]]:
    r = await db.execute(text("SELECT edges FROM agent_graphs ORDER BY last_updated DESC LIMIT 1"))
    row = r.scalar_one_or_none()
    return _parse_edges(row)


async def _agent_access_scopes(db: AsyncSession) -> dict[str, str]:
    """Latest observed access scope per agent from otel_attributes."""
    r = await db.execute(
        text("""
            SELECT DISTINCT ON (agent_id) agent_id,
                COALESCE(otel_attributes->>'pt.agent.access_scope', 'read_only') AS access_scope
            FROM spans
            ORDER BY agent_id, start_time DESC
        """)
    )
    return {str(row["agent_id"]): str(row["access_scope"]) for row in r.mappings()}


async def _compute_all_risk_scores(db: AsyncSession) -> dict[str, Any]:
    eval_r = await db.execute(
        text("""
            SELECT s.agent_id,
                   COUNT(er.result_id) AS eval_count,
                   COALESCE(AVG(er.score), 1.0) AS avg_score,
                   COALESCE(
                       SUM(CASE WHEN er.verdict IN ('fail', 'unknown') THEN 1 ELSE 0 END)::float
                       / NULLIF(COUNT(er.result_id), 0),
                       0.0
                   ) AS err_rate
            FROM spans s
            LEFT JOIN evaluation_results er ON er.span_id = s.span_id
            GROUP BY s.agent_id
            ORDER BY s.agent_id
        """)
    )
    edges = await _latest_graph_edges(db)
    tool_by_agent = await _aggregate_span_tool_rows(db)
    scope_by_agent = await _agent_access_scopes(db)

    items: list[dict[str, Any]] = []
    for row in eval_r.mappings():
        agent_id = str(row["agent_id"])
        err_rate = float(row["err_rate"] or 0.0)
        avg_score = float(row["avg_score"] or 1.0)
        downstream = _downstream_count(agent_id, edges)
        tools = tool_by_agent.get(agent_id, [])
        access_scope = scope_by_agent.get(agent_id, "read_only")
        profile = AgentRiskProfile(
            agent_id=agent_id,
            tool_permissions=tools,
            historical_error_rate=err_rate,
            avg_eval_score=avg_score,
            access_scope=access_scope,
            downstream_agent_count=downstream,
        )
        score = _risk_scorer.compute(profile)
        items.append(
            {
                "agent_id": agent_id,
                "risk_score": score,
                "profile": {
                    "historical_error_rate": err_rate,
                    "avg_eval_score": avg_score,
                    "downstream_agent_count": downstream,
                    "tool_permissions": tools,
                    "access_scope": access_scope,
                },
            }
        )

    return {"items": items, "total": len(items)}


@router.get("/aispm/risk-scores")  # type: ignore[misc]
async def list_risk_scores(
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await _compute_all_risk_scores(db)


@router.get("/aispm/risk-scores/{agent_id}")  # type: ignore[misc]
async def get_risk_score(
    agent_id: str,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    eval_r = await db.execute(
        text("""
            SELECT COUNT(er.result_id) AS eval_count,
                   COALESCE(AVG(er.score), 1.0) AS avg_score,
                   COALESCE(
                       SUM(CASE WHEN er.verdict IN ('fail', 'unknown') THEN 1 ELSE 0 END)::float
                       / NULLIF(COUNT(er.result_id), 0),
                       0.0
                   ) AS err_rate
            FROM spans s
            LEFT JOIN evaluation_results er ON er.span_id = s.span_id
            WHERE s.agent_id = :aid
        """),
        {"aid": agent_id},
    )
    row = eval_r.mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found or no span data")

    edges = await _latest_graph_edges(db)
    tool_r = await db.execute(
        text(
            "SELECT operation_type FROM spans WHERE agent_id = :aid AND operation_type IS NOT NULL"
        ),
        {"aid": agent_id},
    )
    tools = [str(x[0]) for x in tool_r.fetchall() if x[0]]
    scope_r = await db.execute(
        text(
            """
            SELECT COALESCE(otel_attributes->>'pt.agent.access_scope', 'read_only') AS access_scope
            FROM spans WHERE agent_id = :aid
            ORDER BY start_time DESC LIMIT 1
            """
        ),
        {"aid": agent_id},
    )
    scope_maps = scope_r.mappings().all()
    access_scope = str(scope_maps[0]["access_scope"]) if scope_maps else "read_only"
    downstream = _downstream_count(agent_id, edges)
    err_rate = float(row["err_rate"] or 0.0)
    avg_score = float(row["avg_score"] or 1.0)
    profile = AgentRiskProfile(
        agent_id=agent_id,
        tool_permissions=tools,
        historical_error_rate=err_rate,
        avg_eval_score=avg_score,
        access_scope=access_scope,
        downstream_agent_count=downstream,
    )
    score = _risk_scorer.compute(profile)
    return {
        "agent_id": agent_id,
        "risk_score": score,
        "profile": {
            "historical_error_rate": err_rate,
            "avg_eval_score": avg_score,
            "downstream_agent_count": downstream,
            "tool_permissions": tools,
            "access_scope": access_scope,
        },
    }


@router.get("/aispm/blast-radius/{agent_id}")  # type: ignore[misc]
async def get_blast_radius(
    agent_id: str,
    trace_id: str | None = Query(None, description="Optional trace to load graph edges from"),
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    if trace_id:
        gr = await db.execute(
            text(
                "SELECT edges FROM agent_graphs WHERE trace_id = :tid "
                "ORDER BY last_updated DESC LIMIT 1"
            ),
            {"tid": trace_id},
        )
        raw = gr.scalar_one_or_none()
    else:
        gr = await db.execute(
            text("SELECT edges FROM agent_graphs ORDER BY last_updated DESC LIMIT 1")
        )
        raw = gr.scalar_one_or_none()
    edges = _parse_edges(raw)
    if not edges:
        return {
            "agent_id": agent_id,
            "affected_agents": [],
            "severity": "low",
            "edges": [],
        }

    tool_r = await db.execute(text("SELECT agent_id, operation_type FROM spans"))
    tool_map: dict[str, list[str]] = {}
    for row in tool_r.mappings():
        aid = str(row["agent_id"])
        op = str(row["operation_type"] or "")
        tool_map.setdefault(aid, []).append(op)

    result = _blast.estimate(agent_id, edges, tool_permissions=tool_map)
    return {
        "agent_id": agent_id,
        "affected_agents": result.affected_agents,
        "severity": result.severity,
        "edges": [{"from_agent": a, "to_agent": b} for a, b in edges],
    }


@router.get("/aispm/policies")  # type: ignore[misc]
async def list_policies(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:  # noqa: B008
    r = await db.execute(
        text("""
            SELECT policy_id::text AS policy_id, name, max_risk_score, action,
                   max_tool_permissions, allowed_scopes, created_at, updated_at
            FROM aispm_policies
            ORDER BY name
        """)
    )
    items: list[dict[str, Any]] = []
    for row in r.mappings():
        rec = dict(row)
        if rec.get("allowed_scopes") is not None and isinstance(rec["allowed_scopes"], str):
            rec["allowed_scopes"] = json.loads(rec["allowed_scopes"])
        items.append(rec)
    return {"items": items, "total": len(items)}


@router.post(
    "/aispm/policies",
    status_code=201,
    dependencies=[Depends(require_at_least("admin"))],
)  # type: ignore[misc]
async def create_policy(
    body: PolicyCreate,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    pid = str(uuid.uuid4())
    scopes_json = json.dumps(body.allowed_scopes) if body.allowed_scopes is not None else None
    await db.execute(
        text("""
            INSERT INTO aispm_policies (
                policy_id, name, max_risk_score, action, max_tool_permissions, allowed_scopes
            ) VALUES (
                CAST(:pid AS uuid), :name, :max_risk, :action, :mtp, CAST(:scopes AS jsonb)
            )
        """),
        {
            "pid": pid,
            "name": body.name,
            "max_risk": body.max_risk_score,
            "action": body.action,
            "mtp": body.max_tool_permissions,
            "scopes": scopes_json,
        },
    )
    await db.commit()
    await refresh_policy_engine(db)
    gr = await db.execute(
        text(
            "SELECT policy_id::text AS policy_id, name, max_risk_score, action,"
            " max_tool_permissions, allowed_scopes FROM aispm_policies "
            "WHERE policy_id = CAST(:pid AS uuid)"
        ),
        {"pid": pid},
    )
    row = gr.mappings().one()
    rec = dict(row)
    if rec.get("allowed_scopes") is not None and isinstance(rec["allowed_scopes"], str):
        rec["allowed_scopes"] = json.loads(rec["allowed_scopes"])
    return rec


@router.get("/aispm/dashboard")  # type: ignore[misc]
async def aispm_dashboard(
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    scores_resp = await _compute_all_risk_scores(db)
    items = scores_resp["items"]
    violations: list[dict[str, Any]] = []
    for it in items:
        tools = list(it.get("profile", {}).get("tool_permissions") or [])
        tool_count = len(set(tools))
        access_scope = str(it.get("profile", {}).get("access_scope") or "read_only")
        decision = _policy_engine.evaluate(
            it["agent_id"],
            float(it["risk_score"]),
            tool_permission_count=tool_count,
            access_scope=access_scope,
        )
        if decision.action != "allow":
            violations.append(
                {
                    "agent_id": it["agent_id"],
                    "risk_score": it["risk_score"],
                    "action": decision.action,
                    "policy": decision.policy_name,
                    "reason": decision.reason,
                }
            )
    max_risk = max((float(i["risk_score"]) for i in items), default=0.0)
    return {
        "risk_scores": items,
        "policy_violations": violations,
        "summary": {
            "agent_count": len(items),
            "max_risk_score": max_risk,
            "policy_count": len(_policy_engine._policies),  # noqa: SLF001
        },
    }
