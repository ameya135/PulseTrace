from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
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


def _validate_jwt_secret() -> None:
    """Validate that JWT secret is properly configured."""
    if JWT_SECRET is None or JWT_SECRET == "pulsetrace-dev-secret-change-in-prod":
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
    _validate_jwt_secret()
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    hashed = bcrypt.hashpw(password.encode(), salt)
    return hashed.decode()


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

    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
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
            options={
                "require": ["exp", "iat", "iss", "aud"],
            },
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or malformed token",
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
) -> dict:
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


def require_role(*roles: str):
    """
    Dependency to require specific roles for an endpoint.

    Args:
        *roles: Allowed roles

    Returns:
        Dependency function that checks user role
    """

    async def _check(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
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

    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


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
