from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, cast
from uuid import uuid4

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from api.utils.security import is_jwt_blacklisted

# Configuration
JWT_SECRET = os.getenv("PULSETRACE_JWT_SECRET")
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = int(os.getenv("PULSETRACE_JWT_EXPIRATION_HOURS", "24"))
JWT_ISSUER = os.getenv("PULSETRACE_JWT_ISSUER", "pulsetrace-api")
JWT_AUDIENCE = os.getenv("PULSETRACE_JWT_AUDIENCE", "pulsetrace-api")
BCRYPT_ROUNDS = 12  # Higher work factor for better security

_bearer_scheme = HTTPBearer()
_optional_bearer = HTTPBearer(auto_error=False)

_KNOWN_INSECURE_JWT_PLACEHOLDER = "pulsetrace-dev-secret-change-in-prod"  # noqa: S105


def _api_key_role() -> str:
    """Read on each request so tests and reloads can change PULSETRACE_API_KEY_ROLE."""
    return os.getenv("PULSETRACE_API_KEY_ROLE", "admin").strip() or "admin"


def _validate_jwt_secret() -> None:
    """Validate that JWT secret is properly configured."""
    if JWT_SECRET is None or JWT_SECRET == _KNOWN_INSECURE_JWT_PLACEHOLDER:
        raise ValueError(
            "JWT_SECRET must be configured. " "Do not use the default secret in production."
        )

    if len(JWT_SECRET) < 32:
        raise ValueError("JWT_SECRET must be at least 32 characters long")


def hash_password(password: str) -> str:
    """
    Hash password using bcrypt with proper work factor.

    Args:
        password: Password to hash

    Returns:
        Hashed password string
    """
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    hashed = bcrypt.hashpw(password.encode(), salt)
    return str(hashed.decode())


def verify_password(password: str, password_hash: str) -> bool:
    """
    Verify password against hash.

    Args:
        password: Password to verify
        password_hash: Hashed password

    Returns:
        True if password matches hash
    """
    return bool(bcrypt.checkpw(password.encode(), password_hash.encode()))


def create_access_token(
    user_id: str,
    workspace_id: str,
    role: str,
    additional_claims: dict[str, str] | None = None,
) -> str:
    """
    Create a JWT access token.

    Args:
        user_id: User ID
        workspace_id: Workspace ID
        role: User role
        additional_claims: Additional claims to include in token

    Returns:
        JWT token string
    """
    _validate_jwt_secret()
    now = datetime.now(UTC)

    payload = {
        "sub": user_id,
        "workspace_id": workspace_id,
        "role": role,
        "iat": now,
        "exp": now + timedelta(hours=JWT_EXPIRATION_HOURS),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "jti": str(uuid4()),  # JWT ID for revocation tracking
    }

    if additional_claims:
        payload.update(additional_claims)

    assert JWT_SECRET is not None  # ensured by _validate_jwt_secret()
    return cast(str, jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM))


def decode_access_token(token: str) -> dict[str, Any]:
    """
    Decode and validate a JWT access token.

    Args:
        token: JWT token string

    Returns:
        Decoded token payload

    Raises:
        HTTPException: If token is invalid or expired
    """
    _validate_jwt_secret()

    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            audience=JWT_AUDIENCE,
            issuer=JWT_ISSUER,
            options={
                "require": ["exp", "iat", "iss", "aud"],
            },
        )
        return cast(dict[str, Any], payload)
    except jwt.ExpiredSignatureError as err:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        ) from err
    except jwt.InvalidTokenError as err:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or malformed token",
        ) from err


def try_get_actor_dict(request: Request) -> dict[str, Any] | None:
    """Parse API key or JWT without raising (for middleware / audit)."""
    api_key = os.getenv("PULSETRACE_API_KEY", "").strip()
    if api_key and request.headers.get("X-API-Key", "") == api_key:
        return {
            "user_id": "api-key",
            "workspace_id": os.getenv("PULSETRACE_DEFAULT_WORKSPACE_ID", "default"),
            "role": _api_key_role(),
        }
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        try:
            payload = decode_access_token(token)
            return {
                "user_id": str(payload["sub"]),
                "workspace_id": str(payload.get("workspace_id", "default")),
                "role": str(payload.get("role", "member")),
            }
        except Exception:
            return None
    return None


async def get_actor(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(_optional_bearer),
    ] = None,
) -> dict[str, Any]:
    """Resolve actor from X-API-Key (synthetic role) or Bearer JWT."""
    api_key = os.getenv("PULSETRACE_API_KEY", "").strip()
    if api_key and request.headers.get("X-API-Key", "") == api_key:
        return {
            "user_id": "api-key",
            "workspace_id": os.getenv("PULSETRACE_DEFAULT_WORKSPACE_ID", "default"),
            "role": _api_key_role(),
        }
    if credentials and credentials.scheme.lower() == "bearer":
        payload = decode_access_token(credentials.credentials)
        if await is_jwt_blacklisted(credentials.credentials):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has been revoked",
            )
        return {
            "user_id": str(payload["sub"]),
            "workspace_id": str(payload.get("workspace_id", "default")),
            "role": str(payload.get("role", "member")),
        }
    if os.getenv("PULSETRACE_ALLOW_INSECURE_NO_AUTH", "").lower() in ("1", "true", "yes"):
        return {
            "user_id": "insecure-dev",
            "workspace_id": os.getenv("PULSETRACE_DEFAULT_WORKSPACE_ID", "default"),
            "role": _api_key_role(),
        }
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required (X-API-Key or Bearer token)",
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),  # noqa: B008
) -> dict[str, Any]:
    """
    Get current user from JWT token.

    Args:
        credentials: Authorization credentials from request

    Returns:
        Dictionary with user_id, workspace_id, and role

    Raises:
        HTTPException: If token is invalid, blacklisted, or user not found
    """
    token = credentials.credentials
    payload = decode_access_token(token)

    # Check if token is blacklisted
    if await is_jwt_blacklisted(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
        )

    # Note: In production, add user existence check here
    # TODO: Query database to verify user still exists

    return {
        "user_id": payload["sub"],
        "workspace_id": payload["workspace_id"],
        "role": payload["role"],
    }


def require_role(*roles: str) -> Callable[..., Any]:
    """
    Dependency to require specific roles for an endpoint.

    Args:
        *roles: Allowed roles

    Returns:
        Dependency function that checks user role
    """

    async def _check(
        current_user: dict[str, Any] = Depends(get_current_user),  # noqa: B008
    ) -> dict[str, Any]:
        if current_user["role"] not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return current_user

    return _check


def create_refresh_token(user_id: str, workspace_id: str) -> str:
    """
    Create a refresh token with longer expiration.

    Args:
        user_id: User ID
        workspace_id: Workspace ID

    Returns:
        Refresh token string
    """
    _validate_jwt_secret()
    now = datetime.now(UTC)

    payload = {
        "sub": user_id,
        "workspace_id": workspace_id,
        "type": "refresh",
        "iat": now,
        "exp": now + timedelta(days=30),  # 30 days for refresh token
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }

    assert JWT_SECRET is not None  # ensured by _validate_jwt_secret()
    return cast(str, jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM))


async def add_to_blacklist(token: str) -> None:
    """
    Add a token to the JWT blacklist.

    Args:
        token: JWT token to blacklist
    """
    from api.utils.security import add_to_jwt_blacklist

    await add_to_jwt_blacklist(token)


async def remove_from_blacklist(token: str) -> None:
    """
    Remove a token from the JWT blacklist.

    Args:
        token: JWT token to remove from blacklist
    """
    from api.utils.security import remove_from_jwt_blacklist

    await remove_from_jwt_blacklist(token)
