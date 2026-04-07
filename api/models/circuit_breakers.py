from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from api.utils.validation import validate_alert_channel

# Alert channel formats
AlertChannel = (
    EmailStr
    | Literal[
        "slack:#",
        "discord:#",
        "webhook:https://",
        "webhook:http://",
    ]
)


# Circuit breaker condition schemas
class CircuitBreakerCondition(BaseModel):
    """Condition schema for circuit breaker rules."""

    # Loop detection conditions
    max_loop_length: int | None = Field(None, ge=1, le=100)
    max_loop_duration_ms: int | None = Field(None, ge=100, le=300_000)

    # Cost overrun conditions
    max_cost_per_hour: float | None = Field(None, ge=0.0)
    max_cost_per_session: float | None = Field(None, ge=0.0)

    # Stall detection conditions
    max_stall_duration_ms: int | None = Field(None, ge=1000, le=600_000)
    max_agent_idle_ms: int | None = Field(None, ge=1000, le=600_000)

    # Error rate conditions
    max_error_rate: float | None = Field(None, ge=0.0, le=1.0)
    error_rate_window_ms: int | None = Field(None, ge=1000, le=3_600_000)

    # Quality threshold conditions
    min_confidence_threshold: float | None = Field(None, ge=0.0, le=1.0)
    min_score_threshold: float | None = Field(None, ge=0.0, le=1.0)

    # AISPM — fire when computed agent risk score meets/exceeds this threshold (0–1000)
    max_risk_score: float | None = Field(None, ge=0.0, le=1000.0)

    @field_validator("*")
    @classmethod
    def validate_at_least_one(cls, values: dict[str, Any]) -> dict[str, Any]:
        """Require at least one condition field."""
        if not any(v is not None for v in values.values()):
            raise ValueError("At least one condition must be specified")
        return values


class CircuitBreakerRuleCreate(BaseModel):
    """Request model for creating a circuit breaker rule."""

    rule_name: str = Field(..., min_length=1, max_length=200)
    description: str | None = Field(None, max_length=1000)
    trigger_type: Literal[
        "loop",
        "cost_overrun",
        "stall",
        "error_rate",
        "quality_threshold",
        "risk_score_threshold",
    ]
    condition: CircuitBreakerCondition | None = None
    action: Literal["halt", "pause_and_alert", "reroute"]
    reroute_graph_id: str | None = None
    alert_channels: list[str] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("reroute_graph_id")
    @classmethod
    def validate_reroute(cls, v: str | None, info: field_validator.ValidationInfo) -> str | None:
        """Validate reroute_graph_id when action is reroute."""
        if info.data.get("action") == "reroute" and v is None:
            raise ValueError("reroute_graph_id is required when action is 'reroute'")
        return v

    @field_validator("alert_channels")
    @classmethod
    def validate_channels(cls, v: list[str]) -> list[str]:
        """Validate alert channel formats."""
        for channel in v:
            if not validate_alert_channel(channel):
                raise ValueError(f"Invalid alert channel format: {channel}")
        return v


class CircuitBreakerRuleUpdate(BaseModel):
    """Request model for updating a circuit breaker rule."""

    rule_name: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=1000)
    trigger_type: (
        Literal[
            "loop",
            "cost_overrun",
            "stall",
            "error_rate",
            "quality_threshold",
            "risk_score_threshold",
        ]
        | None
    ) = None
    condition: CircuitBreakerCondition | None = None
    action: Literal["halt", "pause_and_alert", "reroute"] | None = None
    reroute_graph_id: str | None = None
    alert_channels: list[str] | None = None
    enabled: bool | None = None

    @field_validator("reroute_graph_id")
    @classmethod
    def validate_reroute(cls, v: str | None, info: field_validator.ValidationInfo) -> str | None:
        """Validate reroute_graph_id when action is reroute."""
        if info.data.get("action") == "reroute" and v is None:
            raise ValueError("reroute_graph_id is required when action is 'reroute'")
        return v

    @field_validator("alert_channels")
    @classmethod
    def validate_channels(cls, v: list[str] | None) -> list[str]:
        """Validate alert channel formats."""
        if v is None:
            return v
        for channel in v:
            if not validate_alert_channel(channel):
                raise ValueError(f"Invalid alert channel format: {channel}")
        return v


class CircuitBreakerRuleResponse(BaseModel):
    """Response model for circuit breaker rules."""

    rule_id: str
    rule_name: str
    description: str | None
    trigger_type: Literal[
        "loop",
        "cost_overrun",
        "stall",
        "error_rate",
        "quality_threshold",
        "risk_score_threshold",
    ]
    action: Literal["halt", "pause_and_alert", "reroute"]
    reroute_graph_id: str | None
    alert_channels: list[str]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class CircuitBreakerEventResponse(BaseModel):
    """Response model for circuit breaker events."""

    event_id: str
    rule_id: str
    rule_name: str
    event_type: Literal["triggered", "recovered"]
    triggered_at: datetime
    details: dict[str, Any]
