from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from api.audit import AuditAction, log_event
from api.auth import try_get_actor_dict
from api.utils.observability import StructuredLogger, extract_request_context

# Paths that bypass authentication (must match mounted router paths)
_NO_AUTH_PATHS = frozenset(
    {
        "/api/v1/health",
        "/api/v1/status",
        "/api/v1/billing/auth/register",
        "/api/v1/billing/auth/login",
        "/api/v1/billing/waitlist",
        "/api/v1/billing/pricing",
        "/api/v1/billing/webhook",
        "/docs",
        "/openapi.json",
    }
)

logger = StructuredLogger(__name__)

_AUDIT_SKIP_PATHS = frozenset(
    {
        "/api/v1/health",
        "/api/v1/status",
        "/docs",
        "/openapi.json",
        "/api/v1/billing/auth/register",
        "/api/v1/billing/auth/login",
    }
)


class AuditMiddleware(BaseHTTPMiddleware):  # type: ignore[misc]
    """Append-only audit entries for authenticated HTTP requests."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        path = request.url.path
        if path in _AUDIT_SKIP_PATHS or path.startswith("/docs"):
            return response
        actor = try_get_actor_dict(request)
        if not actor:
            return response
        client_host = request.client.host if request.client else None
        await log_event(
            actor_id=str(actor["user_id"]),
            actor_role=str(actor["role"]),
            action=AuditAction.access,
            resource_type="http",
            resource_id=None,
            path=path,
            method=request.method,
            status_code=response.status_code,
            ip_address=client_host,
        )
        return response


class APIKeyMiddleware(BaseHTTPMiddleware):  # type: ignore[misc]
    """
    Middleware for API key and JWT authentication.

    Features:
    - Dual authentication support (API key or JWT)
    - Request logging with context
    - Public path exclusions
    - WebSocket bypass
    """

    def __init__(self, app: object) -> None:
        super().__init__(app)
        self._api_key = os.getenv("PULSETRACE_API_KEY", "").strip()
        self._jwt_secret = os.getenv("PULSETRACE_JWT_SECRET", "").strip()
        self._allow_insecure_no_auth = os.getenv(
            "PULSETRACE_ALLOW_INSECURE_NO_AUTH", ""
        ).lower() in ("1", "true", "yes")

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Process incoming request with authentication check."""
        # Log context at start
        request_context = extract_request_context(request)

        # Skip auth for public paths
        if request.url.path in _NO_AUTH_PATHS:
            return await self._log_request(request, call_next, request_context)

        # Refuse to serve without credentials unless explicitly allowed (dev only)
        if not self._api_key and not self._jwt_secret:
            if not self._allow_insecure_no_auth:
                return JSONResponse(
                    status_code=503,
                    content={
                        "detail": (
                            "Authentication is not configured. Set PULSETRACE_API_KEY or "
                            "PULSETRACE_JWT_SECRET, or set PULSETRACE_ALLOW_INSECURE_NO_AUTH=true "
                            "for local development only."
                        ),
                    },
                )
            return await self._log_request(request, call_next, request_context)

        # WebSocket upgrade: same rules as HTTP (X-API-Key or Bearer on the upgrade request)
        if request.headers.get("upgrade", "").lower() == "websocket":
            api_key_valid = self._api_key and request.headers.get("X-API-Key", "") == self._api_key
            bearer_valid = bool(self._jwt_secret) and self._check_bearer(request)
            if not api_key_valid and not bearer_valid:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid or missing credentials for WebSocket"},
                )
            request_context["auth_method"] = "api_key" if api_key_valid else "jwt"
            return await self._log_request(request, call_next, request_context)

        # HTTP: API key or JWT
        api_key_valid = self._api_key and request.headers.get("X-API-Key", "") == self._api_key
        bearer_valid = bool(self._jwt_secret) and self._check_bearer(request)

        if not api_key_valid and not bearer_valid:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key or bearer token"},
            )

        request_context["auth_method"] = "api_key" if api_key_valid else "jwt"

        return await self._log_request(request, call_next, request_context)

    def _check_bearer(self, request: Request) -> bool:
        """Check Bearer token authentication."""
        auth_header = request.headers.get("Authorization", "")

        if not auth_header or not auth_header.startswith("Bearer "):
            return False

        token = auth_header[7:]  # Remove "Bearer " prefix

        try:
            from api.auth import decode_access_token

            decode_access_token(token)
            return True
        except Exception:
            logger.debug("Invalid JWT token in request")
            return False

    async def _log_request(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
        request_context: dict[str, Any],
    ) -> Response:
        """Log request and forward to next middleware."""
        t0 = asyncio.get_event_loop().time()
        response = await call_next(request)
        elapsed_ms = (asyncio.get_event_loop().time() - t0) * 1000

        # Enhanced logging with request context
        logger.info(
            f"{request.method} {request.url.path}",
            **request_context,
            status_code=response.status_code,
            duration_ms=f"{elapsed_ms:.1f}",
        )

        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):  # type: ignore[misc]
    """
    Add security headers to all responses.

    Headers added:
    - Content-Security-Policy (CSP)
    - HSTS (HTTP Strict Transport Security)
    - X-Content-Type-Options
    - X-Frame-Options
    - X-XSS-Protection
    - Referrer-Policy
    - Permissions-Policy
    """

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
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Add security headers to response."""
        response = await call_next(request)

        if self.csp_enabled:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: https:; "
                "font-src 'self'; "
                "connect-src 'self' wss: https:; "
                "frame-ancestors 'none'; "
            )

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
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

        return response


class ResponseTimeMiddleware(BaseHTTPMiddleware):  # type: ignore[misc]
    """
    Track response times and log metrics.

    Uses:
    - asyncio.get_event_loop().time() for high-precision timing
    - Metrics store for aggregation
    - Request context extraction
    """

    def __init__(
        self,
        app: object,
        metrics_store: Any | None = None,
    ) -> None:
        super().__init__(app)

        from api.utils.observability import get_metrics

        self.metrics_store = metrics_store or get_metrics()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Track response time and metrics."""

        start_time = asyncio.get_event_loop().time()
        response = await call_next(request)
        duration_ms = (asyncio.get_event_loop().time() - start_time) * 1000

        # Track metrics
        await self.metrics_store.increment(
            "http.request.count",
            tags={
                "endpoint": request.url.path,
                "method": request.method,
                "status": str(response.status_code),
            },
        )
        await self.metrics_store.histogram(
            "http.request.duration",
            duration_ms,
            tags={
                "endpoint": request.url.path,
                "method": request.method,
            },
        )

        return response
