from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import (
    add_to_blacklist,
    create_access_token,
    get_current_user,
    hash_password,
    require_role,
    verify_password,
)
from api.db import get_db
from api.models.billing import (
    CheckoutRequest,
    JoinWaitlistRequest,
    LoginRequest,
    RegisterRequest,
)
from api.pricing_tiers import PRICING_TIERS
from api.stripe_client import stripe_client
from api.usage import get_daily_usage, get_usage_summary
from api.utils.database import with_transaction

logger = logging.getLogger(__name__)

router = APIRouter(tags=["billing"])


def _slug_from_email(email: str) -> str:
    base = email.split("@")[0].lower().replace(".", "-").replace("+", "-")
    return f"{base}-ws"


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)  # type: ignore[misc]
async def register(
    body: RegisterRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    user_id = str(uuid4())
    password_hash = hash_password(body.password)
    workspace_id = str(uuid4())
    slug = _slug_from_email(str(body.email))
    workspace_name = f"{body.display_name or body.email}'s Workspace"

    async with with_transaction(db):
        existing = await db.execute(
            text("SELECT user_id FROM users WHERE email = :email"),
            {"email": str(body.email)},
        )
        if existing.scalar() is not None:
            raise HTTPException(status_code=409, detail="Email already registered")

        await db.execute(
            text("""
                INSERT INTO users (user_id, email, password_hash, display_name)
                VALUES (:user_id, :email, :password_hash, :display_name)
            """),
            {
                "user_id": user_id,
                "email": str(body.email),
                "password_hash": password_hash,
                "display_name": body.display_name,
            },
        )

        await db.execute(
            text("""
                INSERT INTO workspaces (workspace_id, name, slug, plan)
                VALUES (:workspace_id, :name, :slug, 'free')
            """),
            {
                "workspace_id": workspace_id,
                "name": workspace_name,
                "slug": slug,
            },
        )

        await db.execute(
            text("""
                INSERT INTO workspace_members (workspace_id, user_id, role)
                VALUES (:workspace_id, :user_id, 'owner')
            """),
            {"workspace_id": workspace_id, "user_id": user_id},
        )

    token = create_access_token(user_id, workspace_id, "owner")

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "user_id": user_id,
            "email": str(body.email),
            "display_name": body.display_name,
        },
        "workspace": {
            "workspace_id": workspace_id,
            "name": workspace_name,
            "slug": slug,
            "plan": "free",
        },
    }


@router.post("/auth/login")  # type: ignore[misc]
async def login(
    body: LoginRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    r = await db.execute(
        text("SELECT user_id, email, password_hash, display_name FROM users WHERE email = :email"),
        {"email": body.email},
    )
    row = r.mappings().one_or_none()
    if row is None or not verify_password(body.password, row.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    mr = await db.execute(
        text("""
            SELECT wm.workspace_id, wm.role
            FROM workspace_members wm
            WHERE wm.user_id = :user_id
            ORDER BY wm.joined_at
            LIMIT 1
        """),
        {"user_id": str(row.user_id)},
    )
    membership = mr.mappings().one_or_none()
    if membership is None:
        raise HTTPException(status_code=403, detail="No workspace found")

    wr = await db.execute(
        text("SELECT workspace_id, name, slug, plan FROM workspaces WHERE workspace_id = :wid"),
        {"wid": str(membership.workspace_id)},
    )
    workspace = wr.mappings().one_or_none()

    token = create_access_token(str(row.user_id), str(membership.workspace_id), membership.role)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "user_id": str(row.user_id),
            "email": row.email,
            "display_name": row.display_name,
        },
        "workspace": dict(workspace) if workspace else None,
    }


@router.post("/auth/logout")  # type: ignore[misc]
async def logout(request: Request) -> dict[str, bool]:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer token required")
    await add_to_blacklist(auth_header[7:])
    return {"revoked": True}


@router.get("/workspace")  # type: ignore[misc]
async def get_workspace(
    current_user: dict[str, Any] = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    r = await db.execute(
        text(
            "SELECT workspace_id, name, slug, plan, stripe_customer_id, "
            "created_at, updated_at FROM workspaces WHERE workspace_id = :wid"
        ),
        {"wid": current_user["workspace_id"]},
    )
    row = r.mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return dict(row)


@router.put("/workspace")  # type: ignore[misc]
async def update_workspace(
    body: dict[str, Any],
    current_user: dict[str, Any] = Depends(require_role("owner", "admin")),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    name = body.get("name")
    if not name:
        raise HTTPException(status_code=400, detail="name is required")

    async with with_transaction(db):
        await db.execute(
            text(
                "UPDATE workspaces "
                "SET name = :name, updated_at = NOW() "
                "WHERE workspace_id = :wid"
            ),
            {"name": name, "wid": current_user["workspace_id"]},
        )

    r = await db.execute(
        text(
            "SELECT workspace_id, name, slug, plan, created_at, updated_at "
            "FROM workspaces WHERE workspace_id = :wid"
        ),
        {"wid": current_user["workspace_id"]},
    )
    row = r.mappings().one_or_none()
    return dict(row)


@router.get("/usage")  # type: ignore[misc]
async def get_usage(
    period_days: int = 30,
    current_user: dict[str, Any] = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    return await get_usage_summary(db, current_user["workspace_id"], period_days)


@router.get("/usage/daily")  # type: ignore[misc]
async def get_daily_usage_endpoint(
    period_days: int = 30,
    current_user: dict[str, Any] = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> list[dict[str, Any]]:
    return await get_daily_usage(db, current_user["workspace_id"], period_days)


@router.get("/subscription")  # type: ignore[misc]
async def get_subscription(
    current_user: dict[str, Any] = Depends(get_current_user),  # noqa: B008
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    r = await db.execute(
        text("""
            SELECT subscription_id, workspace_id, stripe_subscription_id,
                   stripe_price_id, plan, status, current_period_start,
                   current_period_end, created_at, updated_at
            FROM subscriptions
            WHERE workspace_id = :wid
            ORDER BY created_at DESC
            LIMIT 1
        """),
        {"wid": current_user["workspace_id"]},
    )
    row = r.mappings().one_or_none()
    if row is None:
        return {"detail": "No active subscription", "plan": "free"}
    return dict(row)


@router.post("/checkout")  # type: ignore[misc]
async def create_checkout(
    body: CheckoutRequest,
    current_user: dict[str, Any] = Depends(require_role("owner")),  # noqa: B008
) -> dict[str, Any]:
    return await stripe_client.create_checkout_session(
        workspace_id=current_user["workspace_id"],
        price_id=body.price_id,
        success_url=body.success_url,
        cancel_url=body.cancel_url,
    )


@router.post("/webhook")  # type: ignore[misc]
async def stripe_webhook(request: Request) -> dict[str, Any]:
    payload = await request.body()
    signature = request.headers.get("Stripe-Signature", "")

    try:
        return await stripe_client.handle_webhook(payload, signature)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/waitlist", status_code=status.HTTP_201_CREATED)  # type: ignore[misc]
async def join_waitlist(
    body: JoinWaitlistRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    entry_id = str(uuid4())
    async with with_transaction(db):
        existing = await db.execute(
            text("SELECT entry_id FROM waitlist WHERE email = :email"),
            {"email": str(body.email)},
        )
        if existing.scalar() is not None:
            raise HTTPException(status_code=409, detail="Email already on waitlist")

        await db.execute(
            text("""
                INSERT INTO waitlist (entry_id, email, company, use_case, plan_interest)
                VALUES (:entry_id, :email, :company, :use_case, :plan_interest)
            """),
            {
                "entry_id": entry_id,
                "email": str(body.email),
                "company": body.company,
                "use_case": body.use_case,
                "plan_interest": body.plan_interest,
            },
        )

    return {
        "entry_id": entry_id,
        "email": str(body.email),
        "status": "registered",
    }


@router.get("/pricing")  # type: ignore[misc]
async def get_pricing() -> list[dict[str, Any]]:
    tiers = []
    for plan, details in PRICING_TIERS.items():
        tiers.append({"plan": plan, **details})
    return tiers
