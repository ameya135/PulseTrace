from __future__ import annotations

import os
from typing import Any

PRICING_TIERS: dict[str, dict[str, Any]] = {
    "free": {
        "price_monthly": 0,
        "spans_per_month": 10_000,
        "evals_per_month": 5_000,
        "retention_days": 7,
        "tier4_enabled": False,
    },
    "pro_starter": {
        "price_monthly": 99,
        "spans_per_month": 100_000,
        "evals_per_month": 50_000,
        "retention_days": 30,
        "tier4_enabled": True,
    },
    "pro_team": {
        "price_monthly": 149,
        "spans_per_month": 500_000,
        "evals_per_month": 250_000,
        "retention_days": 90,
        "tier4_enabled": True,
    },
    "pro_enterprise": {
        "price_monthly": 299,
        "spans_per_month": None,
        "evals_per_month": None,
        "retention_days": 365,
        "tier4_enabled": True,
    },
}

STRIPE_PRICE_IDS: dict[str, str] = {
    "pro_starter": os.getenv("STRIPE_PRICE_ID_PRO_STARTER", "price_dev_pro_starter"),
    "pro_team": os.getenv("STRIPE_PRICE_ID_PRO_TEAM", "price_dev_pro_team"),
    "pro_enterprise": os.getenv("STRIPE_PRICE_ID_PRO_ENTERPRISE", "price_dev_pro_enterprise"),
}


def get_tier_limits(plan: str) -> dict[str, Any]:
    return PRICING_TIERS.get(plan, PRICING_TIERS["free"])


def get_price_id(plan: str) -> str | None:
    return STRIPE_PRICE_IDS.get(plan)
