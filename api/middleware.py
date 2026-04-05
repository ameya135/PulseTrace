from __future__ import annotations

import logging
import os
import time
from collections.abc import Awaitable, Callable

import jwt
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

logger = logging.getLogger(__name__)

_NO_AUTH_PATHS = frozenset(
    {
        "/api/v1/health",
        "/api/v1/status",
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/billing/waitlist",
        "/api/v1/billing/pricing",
        "/api/v1/billing/webhook",
        "/api/docs",
        "/openapi.json",
    }
)


class APIKeyMiddleware(BaseHTTPMiddleware):  # type: ignore[misc]
    def __init__(self, app: object, **kwargs: object) -> None:
        super().__init__(app, **kwargs)
        self._api_key = os.getenv("PULSETRACE_API_KEY", "")
        self._jwt_secret = os.getenv("PULSETRACE_JWT_SECRET", "")

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.url.path in _NO_AUTH_PATHS:
            return await self._log_request(request, call_next)
        if request.headers.get("upgrade", "").lower() == "websocket":
            return await self._log_request(request, call_next)

        if self._api_key:
            api_key_valid = request.headers.get("X-API-Key", "") == self._api_key
            bearer_valid = False
            if not api_key_valid and self._jwt_secret:
                bearer_valid = self._check_bearer(request)
            if not api_key_valid and not bearer_valid:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid or missing API key"},
                )

        return await self._log_request(request, call_next)

    def _check_bearer(self, request: Request) -> bool:
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return False
        token = auth_header[7:]
        try:
            jwt.decode(token, self._jwt_secret, algorithms=["HS256"])
            return True
        except (jwt.InvalidTokenError, Exception):
            return False

    async def _log_request(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        logger.info(
            "%s %s → %d (%.1fms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response
