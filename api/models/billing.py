from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from api.utils.validation import validate_email_rfc, validate_password_strength


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str | None = Field(None, max_length=200)

    @field_validator("email")
    @classmethod
    def email_is_rfc_valid(cls, value: EmailStr) -> EmailStr:
        is_valid, error = validate_email_rfc(str(value))
        if not is_valid:
            raise ValueError(error or "Invalid email")
        return value

    @field_validator("password")
    @classmethod
    def password_is_strong(cls, value: str) -> str:
        is_valid, errors = validate_password_strength(value)
        if not is_valid:
            raise ValueError("; ".join(errors))
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def email_is_rfc_valid(cls, value: EmailStr) -> EmailStr:
        is_valid, error = validate_email_rfc(str(value))
        if not is_valid:
            raise ValueError(error or "Invalid email")
        return value


class CheckoutRequest(BaseModel):
    price_id: str = Field(..., min_length=1)
    success_url: str = Field(..., min_length=1)
    cancel_url: str = Field(..., min_length=1)


class JoinWaitlistRequest(BaseModel):
    email: EmailStr
    company: str | None = Field(None, max_length=200)
    use_case: str | None = Field(None, max_length=2000)
    plan_interest: Literal["pro_starter", "pro_team", "pro_enterprise"] | None = None

    @field_validator("email")
    @classmethod
    def email_is_rfc_valid(cls, value: EmailStr) -> EmailStr:
        is_valid, error = validate_email_rfc(str(value))
        if not is_valid:
            raise ValueError(error or "Invalid email")
        return value


class User(BaseModel):
    user_id: str
    email: EmailStr
    display_name: str | None = None
    created_at: datetime
    updated_at: datetime


class Workspace(BaseModel):
    workspace_id: str
    name: str
    slug: str
    plan: Literal["free", "pro_starter", "pro_team", "pro_enterprise"] = "free"
    stripe_customer_id: str | None = None
    created_at: datetime
    updated_at: datetime


class WorkspaceMember(BaseModel):
    workspace_id: str
    user_id: str
    role: Literal["owner", "admin", "member", "viewer"] = "member"
    joined_at: datetime
    user: User | None = None


class UsageSummary(BaseModel):
    workspace_id: str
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
    subscription_id: str
    workspace_id: str
    stripe_subscription_id: str
    stripe_price_id: str
    plan: str
    status: Literal["active", "past_due", "canceled", "trialing"] = "active"
    current_period_start: datetime
    current_period_end: datetime
    created_at: datetime
    updated_at: datetime


class WaitlistEntry(BaseModel):
    entry_id: str
    email: EmailStr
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
