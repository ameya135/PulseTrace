from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class Workspace(BaseModel):
    workspace_id: UUID
    name: str
    slug: str
    plan: Literal["free", "pro_starter", "pro_team", "pro_enterprise"] = "free"
    stripe_customer_id: str | None = None
    created_at: datetime
    updated_at: datetime


class User(BaseModel):
    user_id: UUID
    email: str
    display_name: str | None = None
    created_at: datetime
    updated_at: datetime


class WorkspaceMember(BaseModel):
    workspace_id: UUID
    user_id: UUID
    role: Literal["owner", "admin", "member", "viewer"] = "member"
    joined_at: datetime
    user: User | None = None


class UsageSummary(BaseModel):
    workspace_id: UUID
    span_ingested: int = 0
    eval_run: int = 0
    tier4_call: int = 0
    period_days: int = 30


class DailyUsage(BaseModel):
    date: str
    span_ingested: int = 0
    eval_run: int = 0
    tier4_call: int = 0


class Subscription(BaseModel):
    subscription_id: UUID
    workspace_id: UUID
    stripe_subscription_id: str
    stripe_price_id: str
    plan: str
    status: Literal["active", "past_due", "canceled", "trialing"] = "active"
    current_period_start: datetime
    current_period_end: datetime
    created_at: datetime
    updated_at: datetime


class WaitlistEntry(BaseModel):
    entry_id: UUID
    email: str
    company: str | None = None
    use_case: str | None = None
    plan_interest: Literal["pro_starter", "pro_team", "pro_enterprise"] | None = None
    created_at: datetime
    contacted_at: datetime | None = None


class PricingTier(BaseModel):
    plan: str
    price_monthly: int
    spans_per_month: int | None
    evals_per_month: int | None
    retention_days: int
    tier4_enabled: bool


class CreateWorkspaceRequest(BaseModel):
    name: str
    slug: str


class RegisterRequest(BaseModel):
    email: str
    password: str
    display_name: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class JoinWaitlistRequest(BaseModel):
    email: str
    company: str | None = None
    use_case: str | None = None
    plan_interest: Literal["pro_starter", "pro_team", "pro_enterprise"] | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: User
    workspace: Workspace


class CheckoutRequest(BaseModel):
    price_id: str
    success_url: str
    cancel_url: str


class CheckoutResponse(BaseModel):
    checkout_url: str
    session_id: str
