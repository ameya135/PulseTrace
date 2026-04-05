from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

if TYPE_CHECKING:
    from collections.abc import Callable

JWT_SECRET = os.getenv("PULSETRACE_JWT_SECRET", "pulsetrace-dev-secret-change-in-prod")
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = int(os.getenv("PULSETRACE_JWT_EXPIRATION_HOURS", "24"))

_bearer_scheme = HTTPBearer()


def hash_password(password: str) -> str:
    return str(bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode())


def verify_password(password: str, password_hash: str) -> bool:
    return bool(bcrypt.checkpw(password.encode(), password_hash.encode()))


def create_access_token(user_id: str, workspace_id: str, role: str) -> str:
    now = datetime.now(UTC)
    return str(
        jwt.encode(
            {
                "sub": user_id,
                "workspace_id": workspace_id,
                "role": role,
                "iat": now,
                "exp": now + timedelta(hours=JWT_EXPIRATION_HOURS),
            },
            JWT_SECRET,
            algorithm=JWT_ALGORITHM,
        )
    )


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return dict(jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM]))
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        ) from exc


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),  # noqa: B008
) -> dict[str, Any]:
    payload = decode_access_token(credentials.credentials)
    return {
        "user_id": payload["sub"],
        "workspace_id": payload["workspace_id"],
        "role": payload["role"],
    }


def require_role(*roles: str) -> Callable[..., Any]:
    async def _check(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:  # noqa: B008
        if current_user["role"] not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return current_user

    return _check
