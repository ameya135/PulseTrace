from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class Span(BaseModel):
    span_id: UUID
    trace_id: UUID
    parent_span_id: UUID | None = None
    session_id: UUID
    agent_id: str
    agent_name: str
    agent_role: str | None = None
    framework: Literal["langgraph", "autogen", "crewai", "openai-agents", "mcp", "custom"]
    operation_type: Literal[
        "llm_call",
        "tool_call",
        "subagent_invocation",
        "handoff",
        "message_send",
        "message_receive",
        "state_update",
        "decision",
    ]
    start_time: datetime
    end_time: datetime | None = None
    duration_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    model: str | None = None
    cost_usd: float | None = None
    input_payload: dict[str, Any] | None = None
    output_payload: dict[str, Any] | None = None
    status: Literal["ok", "error", "timeout"] = "ok"
    error_message: str | None = None
    otel_attributes: dict[str, Any] = Field(default_factory=dict)
    context_events: list[ContextEvent] = Field(default_factory=list)
    context_snapshot: dict[str, Any] | None = None  # Optional full snapshot

    @field_validator("duration_ms")
    @classmethod
    def duration_must_be_non_negative(cls, v: float | None) -> float | None:
        if v is not None and v < 0:
            raise ValueError("duration_ms must be non-negative")
        return v


class AgentEvent(BaseModel):
    event_id: UUID
    span_id: UUID
    trace_id: UUID
    session_id: UUID
    agent_id: str
    event_type: Literal[
        "start",
        "stop",
        "handoff",
        "subagent_invocation",
        "tool_invoke",
        "message_send",
        "message_receive",
        "state_update",
        "error",
    ]
    timestamp: datetime
    payload: dict[str, Any] = Field(default_factory=dict)
    target_agent_id: str | None = None


class WorkflowTrace(BaseModel):
    trace_id: UUID
    session_id: UUID
    workflow_name: str | None = None
    start_time: datetime
    end_time: datetime | None = None
    duration_ms: float | None = None
    total_cost_usd: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    agent_count: int = 0
    span_count: int = 0
    status: Literal["running", "completed", "failed", "timed_out"] = "running"
    failure_mode: Literal["loop", "cascade", "stall", "cost_overrun", "schema_violation"] | None = (
        None
    )
    evaluation_summary: dict[str, Any] | None = None

    @field_validator("duration_ms")
    @classmethod
    def duration_must_be_non_negative(cls, v: float | None) -> float | None:
        if v is not None and v < 0:
            raise ValueError("duration_ms must be non-negative")
        return v


class EvaluationResult(BaseModel):
    result_id: UUID
    span_id: UUID
    trace_id: UUID
    evaluation_type: Literal[
        "loop_topological",
        "loop_semantic_stall",
        "loop_convergence",
        "cascading_failure",
        "cost_anomaly",
        "session_degradation",
        "faithfulness",
        "rag_faithfulness",
        "mcp_compliance",
        "quality_regression",
    ]
    tier_used: Literal[1, 2, 3, 4]
    score: float  # 0.0 – 1.0
    confidence: float  # 0.0 – 1.0
    verdict: Literal["pass", "warn", "fail", "unknown"]
    details: dict[str, Any] = Field(default_factory=dict)
    model_used: str | None = None
    latency_ms: float = 0.0
    timestamp: datetime
    llm_call_made: bool = False

    @field_validator("score", "confidence")
    @classmethod
    def must_be_unit_interval(cls, v: float) -> float:
        if not (0.0 <= v <= 1.0):
            raise ValueError(f"score/confidence must be between 0.0 and 1.0, got {v}")
        return v


class AgentNode(BaseModel):
    agent_id: str
    agent_name: str
    agent_role: str | None = None
    framework: str
    span_count: int = 0
    total_cost_usd: float = 0.0
    evaluation_scores: dict[str, float] = Field(default_factory=dict)


class AgentEdge(BaseModel):
    source_agent_id: str
    target_agent_id: str
    edge_type: Literal["handoff", "tool_call", "message"]
    span_id: UUID
    timestamp: datetime
    traversal_count: int = 1


class AgentGraph(BaseModel):
    graph_id: UUID
    session_id: UUID
    trace_id: UUID
    nodes: list[AgentNode] = Field(default_factory=list)
    edges: list[AgentEdge] = Field(default_factory=list)
    has_cycle: bool = False
    cycle_paths: list[list[str]] = Field(default_factory=list)
    last_updated: datetime


class ContextEvent(BaseModel):
    event_id: UUID
    span_id: UUID
    event_type: Literal["context_write", "context_read", "context_miss"]
    context_key: str
    agent_id: str
    timestamp: datetime
    value_hash: str | None = None  # SHA-256 for change detection
    value_preview: str | None = None  # First 100 chars for quick display
    value_size_bytes: int = 0  # For storage planning
    found: bool = True  # For context_miss events


class CircuitBreakerRule(BaseModel):
    rule_id: UUID
    rule_name: str
    description: str | None = None
    trigger_type: Literal[
        "loop",
        "cost_overrun",
        "stall",
        "error_rate",
        "quality_threshold",
        "risk_score_threshold",
    ]
    condition: dict[str, Any]
    action: Literal["halt", "pause_and_alert", "reroute"]
    reroute_graph_id: UUID | None = None
    alert_channels: list[str] = Field(default_factory=list)
    enabled: bool = True
    created_at: datetime
    updated_at: datetime
