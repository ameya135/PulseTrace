from __future__ import annotations

import asyncio
import os
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from typing import Any

from fastapi import HTTPException, Request, status
from starlette.datastructures import Headers
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response


@dataclass
class RateLimitBucket:
    """Rate limit bucket using sliding window algorithm."""
    requests: deque[float]
    max_requests: int
    window_seconds: int

    def is_allowed(self) -> bool:
        """Check if request is allowed under rate limit."""
        now = time.time()
        # Remove requests outside the time window
        while self.requests and self.requests[0] <= now - self.window_seconds:
            self.requests.popleft()

        return len(self.requests) < self.max_requests

    def add_request(self) -> None:
        """Add a request to the bucket."""
        self.requests.append(time.time())


class RateLimiter:
    """
    In-memory rate limiter using sliding window algorithm.

    For production, consider Redis-based implementation.
    """

    def __init__(self, max_requests: int = 100, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, RateLimitBucket] = defaultdict(
            lambda: RateLimitBucket(
                requests=deque(maxlen=max_requests * 2),
                max_requests=max_requests,
                window_seconds=window_seconds,
            )
        )

    def _get_key(self, request: Request) -> str:
        """Generate rate limit key from request."""
        # Try API key first
        api_key = request.headers.get("X-API-Key")
        if api_key:
            return f"apikey:{api_key[:20]}"

        # Try user ID from JWT (if available)
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]
            # Simplified: use token hash as key (in prod, decode JWT)
            import hashlib

            return f"jwt:{hashlib.sha256(token.encode()).hexdigest()[:20]}"

        # Fallback to IP
        forwarded_for = request.headers.get("X-Forwarded-For", "")
        client_ip = forwarded_for.split(",")[0].strip() if forwarded_for else request.client.host
        return f"ip:{client_ip}"

    def is_allowed(self, request: Request) -> tuple[bool, int]:
        """
        Check if request is allowed.

        Returns (is_allowed, retry_after_seconds).
        """
        key = self._get_key(request)
        bucket = self._buckets[key]

        if bucket.is_allowed():
            bucket.add_request()
            return (True, 0)
        else:
            # Calculate retry time
            oldest_request = bucket.requests[0] if bucket.requests else time.time()
            retry_after = int(oldest_request + self.window_seconds - time.time())
            return (False, max(1, retry_after))


# Global rate limiter instances
_rate_limiters: dict[str, RateLimiter] = {}


def get_rate_limiter(
    name: str = "default",
    max_requests: int = 100,
    window_seconds: int = 60,
) -> RateLimiter:
    """Get or create a named rate limiter."""
    if name not in _rate_limiters:
        _rate_limiters[name] = RateLimiter(max_requests, window_seconds)
    return _rate_limiters[name]


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware to apply rate limiting to all requests."""

    def __init__(
        self,
        app: object,
        rate_limiter: RateLimiter | None = None,
        exempt_paths: set[str] | None = None,
    ) -> None:
        super().__init__(app)
        self.rate_limiter = rate_limiter or get_rate_limiter()
        self.exempt_paths = exempt_paths or set()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Response],
    ) -> Response:
        # Skip rate limiting for exempt paths
        if request.url.path in self.exempt_paths:
            return await call_next(request)

        # Check rate limit
        allowed, retry_after = self.rate_limiter.is_allowed(request)

        if not allowed:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": "Rate limit exceeded",
                    "retry_after": retry_after,
                },
                headers={"Retry-After": str(retry_after)},
            )

        return await call_next(request)


# JWT Blacklist (in-memory for development, use Redis for production)
_jwt_blacklist: set[str] = set()
_jwt_blacklist_lock = asyncio.Lock()


async def add_to_jwt_blacklist(token: str) -> None:
    """Add a token to the JWT blacklist."""
    async with _jwt_blacklist_lock:
        _jwt_blacklist.add(token)


async def remove_from_jwt_blacklist(token: str) -> None:
    """Remove a token from the JWT blacklist."""
    async with _jwt_blacklist_lock:
        _jwt_blacklist.discard(token)


async def is_jwt_blacklisted(token: str) -> bool:
    """Check if a token is blacklisted."""
    async with _jwt_blacklist_lock:
        return token in _jwt_blacklist


async def clear_jwt_blacklist() -> None:
    """Clear the JWT blacklist (for testing/maintenance)."""
    async with _jwt_blacklist_lock:
        _jwt_blacklist.clear()


# Decorator to require JWT not be blacklisted
def require_jwt_blacklist():
    """Decorator to check if JWT is not blacklisted."""

    async def check_token(request: Request) -> Request:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
            if await is_jwt_blacklisted(token):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Token has been revoked",
                )
        return request

    return check_token


# Security Headers Middleware
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Middleware to add security headers to all responses."""

    def __init__(
        self,
        app: object,
        csp_enabled: bool = True,
        hsts_enabled: bool = True,
        hsts_max_age: int = 31536000,  # 1 year
    ) -> None:
        super().__init__(app)
        self.csp_enabled = csp_enabled
        self.hsts_enabled = hsts_enabled
        self.hsts_max_age = hsts_max_age

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Response],
    ) -> Response:
        response = await call_next(request)

        # Content Security Policy
        if self.csp_enabled:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: https:; "
                "font-src 'self'; "
                "connect-src 'self' wss: https:; "
                "frame-ancestors 'none';"
            )

        # HSTS (HTTP Strict Transport Security)
        if self.hsts_enabled:
            response.headers["Strict-Transport-Security"] = (
                f"max-age={self.hsts_max_age}; includeSubDomains; preload"
            )

        # X-Content-Type-Options
        response.headers["X-Content-Type-Options"] = "nosniff"

        # X-Frame-Options
        response.headers["X-Frame-Options"] = "DENY"

        # X-XSS-Protection
        response.headers["X-XSS-Protection"] = "1; mode=block"

        # Referrer Policy
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # Permissions Policy
        response.headers["Permissions-Policy"] = (
            "geolocation=(), microphone=(), camera=()"
        )

        return response


# CSRF Protection (simplified for API)
# For full web app, use double-submit cookie pattern
class CSRFMiddleware(BaseHTTPMiddleware):
    """
    Basic CSRF protection for API endpoints.

    Note: For full CSRF protection in web applications,
    use double-submit cookie pattern or Synchronizer Token Pattern.
    """

    CSRF_HEADER = "X-CSRF-Token"

    def __init__(
        self,
        app: object,
        exempt_methods: set[str] | None = None,
        exempt_paths: set[str] | None = None,
    ) -> None:
        super().__init__(app)
        self.exempt_methods = exempt_methods or {"GET", "HEAD", "OPTIONS"}
        self.exempt_paths = exempt_paths or set()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Response],
    ) -> Response:
        # Skip CSRF for safe methods and exempt paths
        if request.method in self.exempt_methods or request.url.path in self.exempt_paths:
            return await call_next(request)

        # For POST/PUT/DELETE, check CSRF token
        # In production, this should be validated against session
        csrf_token = request.headers.get(self.CSRF_HEADER)
        if not csrf_token:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "CSRF token required"},
            )

        return await call_next(request)


def generate_csrf_token() -> str:
    """Generate a random CSRF token."""
    import secrets

    return secrets.token_urlsafe(32)
