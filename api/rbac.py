"""Role-based access control dependencies."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import Depends, HTTPException, status

from api.auth import get_actor

ROLE_RANK: dict[str, int] = {
    "viewer": 10,
    "member": 20,
    "admin": 30,
    "owner": 40,
}


def require_at_least(
    min_role: str,
) -> Callable[..., Awaitable[dict[str, Any]]]:
    """Require actor role >= min_role (viewer < member < admin < owner)."""

    async def _check(
        actor: Annotated[dict[str, Any], Depends(get_actor)],
    ) -> dict[str, Any]:
        r = actor.get("role", "viewer")
        if ROLE_RANK.get(r, 0) < ROLE_RANK.get(min_role, 0):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return actor

    return _check
