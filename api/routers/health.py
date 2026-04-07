from __future__ import annotations

import os

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")  # type: ignore[misc]
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/status")  # type: ignore[misc]
async def status() -> dict[str, object]:
    return {
        "status": "ok",
        "eval_tier_max": int(os.getenv("PULSETRACE_EVAL_TIER_MAX", "2")),
        "model_bundle_version": "0.1.0",
    }
