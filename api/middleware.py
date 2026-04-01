from __future__ import annotations

import logging
import os
import time
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

logger = logging.getLogger(__name__)


class APIKeyMiddleware(BaseHTTPMiddleware):  # type: ignore[misc]
    """Validates X-API-Key header when PULSETRACE_API_KEY env var is set."""

    def __init__(self, app: object, **kwargs: object) -> None:
        super().__init__(app, **kwargs)
        self._api_key = os.getenv("PULSETRACE_API_KEY", "")

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        # Health and WebSocket endpoints bypass auth
        if request.url.path in ("/api/v1/health", "/api/v1/status"):
            return await call_next(request)
        if request.headers.get("upgrade", "").lower() == "websocket":
            return await call_next(request)

        if self._api_key:
            provided = request.headers.get("X-API-Key", "")
            if provided != self._api_key:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid or missing API key"},
                )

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
