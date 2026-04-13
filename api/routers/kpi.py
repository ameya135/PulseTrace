"""Internal KPI snapshot (admin-only)."""

from __future__ import annotations

import os
import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends

from api.rbac import require_at_least

router = APIRouter(
    tags=["internal-kpi"],
    dependencies=[Depends(require_at_least("admin"))],
)

_github_stars_cache: tuple[float, int] | None = None
_CACHE_TTL = 3600.0


async def _github_stars(repo: str = "pulsetrace/pulsetrace") -> int | None:
    global _github_stars_cache
    now = time.time()
    if _github_stars_cache and now - _github_stars_cache[0] < _CACHE_TTL:
        return _github_stars_cache[1]
    token = os.getenv("GITHUB_TOKEN", "").strip()
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"https://api.github.com/repos/{repo}", headers=headers)
            if r.status_code != 200:
                return None
            data = r.json()
            stars = int(data.get("stargazers_count", 0))
            _github_stars_cache = (now, stars)
            return stars
    except (httpx.HTTPError, ValueError, KeyError):
        return None


@router.get("/internal/kpi")  # type: ignore[misc]
async def internal_kpi() -> dict[str, Any]:
    """Aggregated internal metrics (extend with billing DB as needed)."""
    stars = await _github_stars()
    return {
        "github_stars": stars,
        "wai_estimate": None,
        "eval_count_estimate": None,
        "mrr_usd": None,
        "note": "Wire billing and DB metrics in production.",
    }
