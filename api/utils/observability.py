from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Callable, Generator
from contextlib import contextmanager
from functools import wraps
from typing import Any

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response


# Structured logger with context
class StructuredLogger:
    """
    Structured logger that adds context to all log messages.

    Usage:
        logger = StructuredLogger(__name__)
        logger.info("Message", extra={"user_id": "123", "action": "login"})
    """

    def __init__(self, name: str) -> None:
        self._logger = logging.getLogger(name)
        self._context: dict[str, Any] = {}

    def with_context(self, **kwargs: Any) -> StructuredLogger:
        """Add context to this logger instance."""
        new_logger = StructuredLogger(self._logger.name)
        new_logger._context = {**self._context, **kwargs}
        return new_logger

    @contextmanager
    def context(self, **kwargs: Any) -> Generator[StructuredLogger, None, None]:
        """Context manager for temporary context."""
        old_context = self._context.copy()
        self._context.update(kwargs)
        try:
            yield self
        finally:
            self._context = old_context

    def _log(
        self,
        level: int,
        msg: str,
        *args: Any,
        exc_info: bool = False,
        **kwargs: Any,
    ) -> None:
        """Internal logging method."""
        extra = {**self._context, **kwargs}
        extra["log_id"] = str(uuid.uuid4())
        extra["timestamp"] = time.time()
        self._logger.log(level, msg, *args, extra=extra, exc_info=exc_info)

    def debug(self, msg: str, *args: Any, **kwargs: Any) -> None:
        self._log(logging.DEBUG, msg, *args, **kwargs)

    def info(self, msg: str, *args: Any, **kwargs: Any) -> None:
        self._log(logging.INFO, msg, *args, **kwargs)

    def warning(self, msg: str, *args: Any, **kwargs: Any) -> None:
        self._log(logging.WARNING, msg, *args, **kwargs)

    def error(self, msg: str, *args: Any, exc_info: bool = False, **kwargs: Any) -> None:
        self._log(logging.ERROR, msg, *args, exc_info=exc_info, **kwargs)

    def critical(self, msg: str, *args: Any, exc_info: bool = False, **kwargs: Any) -> None:
        self._log(logging.CRITICAL, msg, *args, exc_info=exc_info, **kwargs)


# In-memory metrics store
class MetricsStore:
    """
    In-memory metrics store for application metrics.

    For production, consider Prometheus, StatsD, or similar.
    """

    def __init__(self) -> None:
        self._counters: defaultdict[str, int] = defaultdict(int)
        self._gauges: defaultdict[str, list[float]] = defaultdict(list)
        self._histograms: defaultdict[str, list[float]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def increment(
        self, name: str, value: int = 1, tags: dict[str, str] | None = None
    ) -> None:
        """Increment a counter metric."""
        key = self._make_key(name, tags)
        async with self._lock:
            self._counters[key] += value

    async def gauge(self, name: str, value: float, tags: dict[str, str] | None = None) -> None:
        """Set a gauge metric value."""
        key = self._make_key(name, tags)
        async with self._lock:
            self._gauges[key].append(value)
            # Keep only last 100 values
            if len(self._gauges[key]) > 100:
                self._gauges[key] = self._gauges[key][-100:]

    async def histogram(self, name: str, value: float, tags: dict[str, str] | None = None) -> None:
        """Record a value in a histogram metric."""
        key = self._make_key(name, tags)
        async with self._lock:
            self._histograms[key].append(value)
            # Keep only last 1000 values
            if len(self._histograms[key]) > 1000:
                self._histograms[key] = self._histograms[key][-1000:]

    async def get_counter(self, name: str, tags: dict[str, str] | None = None) -> int:
        """Get current counter value."""
        key = self._make_key(name, tags)
        async with self._lock:
            return self._counters.get(key, 0)

    async def get_gauge_stats(
        self,
        name: str,
        tags: dict[str, str] | None = None,
    ) -> dict[str, float] | None:
        """Get gauge statistics (min, max, avg, count)."""
        key = self._make_key(name, tags)
        async with self._lock:
            values = self._gauges.get(key)
            if not values:
                return None
            return {
                "count": len(values),
                "min": min(values),
                "max": max(values),
                "avg": sum(values) / len(values),
            }

    async def get_histogram_stats(
        self,
        name: str,
        tags: dict[str, str] | None = None,
    ) -> dict[str, float] | None:
        """Get histogram statistics (count, min, max, avg, p50, p95, p99)."""
        key = self._make_key(name, tags)
        async with self._lock:
            values = self._histograms.get(key)
            if not values:
                return None
            sorted_values = sorted(values)
            count = len(values)
            return {
                "count": count,
                "min": sorted_values[0],
                "max": sorted_values[-1],
                "avg": sum(values) / count,
                "p50": sorted_values[int(count * 0.5)],
                "p95": sorted_values[int(count * 0.95)],
                "p99": sorted_values[int(count * 0.99)],
            }

    def _make_key(self, name: str, tags: dict[str, str] | None) -> str:
        """Create a key from name and tags."""
        if tags:
            tag_str = ",".join(f"{k}={v}" for k, v in sorted(tags.items()))
            return f"{name}[{tag_str}]"
        return name

    async def reset(self) -> None:
        """Reset all metrics."""
        async with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._histograms.clear()


# Global metrics store
_metrics = MetricsStore()


def get_metrics() -> MetricsStore:
    """Get the global metrics store."""
    return _metrics


# Decorator for tracking endpoint metrics
def track_metrics(metric_name: str, tags: dict[str, str] | None = None) -> Callable[..., Any]:
    """Decorator to track request metrics for an endpoint."""

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            start_time = asyncio.get_event_loop().time()

            try:
                result = await func(*args, **kwargs)
                # Track success
                await _metrics.increment(f"{metric_name}.success", tags=tags)
                return result
            except Exception as e:
                # Track failure
                await _metrics.increment(
                    f"{metric_name}.error", tags={**(tags or {}), "error": type(e).__name__}
                )
                raise
            finally:
                # Track duration
                duration = (asyncio.get_event_loop().time() - start_time) * 1000
                await _metrics.histogram(f"{metric_name}.duration", duration, tags=tags)

        return wrapper

    return decorator


# Decorator for tracing
def traced(span_name: str) -> Callable[..., Any]:
    """Decorator to add tracing context to logs."""

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            trace_id = str(uuid.uuid4())
            logger = StructuredLogger(func.__module__).with_context(
                trace_id=trace_id,
                span_name=span_name,
            )

            logger.debug(f"Starting {span_name}")

            try:
                result = await func(*args, **kwargs)
                logger.info(f"Completed {span_name}")
                return result
            except Exception as e:
                logger.error(f"Failed {span_name}", exc_info=True, error=str(e))
                raise

        return wrapper

    return decorator


# Request context extraction
def extract_request_context(request: Request) -> dict[str, Any]:
    """Extract structured context from a FastAPI request."""
    sensitive_keys = frozenset(
        {"token", "access_token", "refresh_token", "code", "password", "secret", "api_key"}
    )
    raw_q = dict(request.query_params)
    safe_q = {k: ("[redacted]" if k.lower() in sensitive_keys else v) for k, v in raw_q.items()}
    context: dict[str, Any] = {
        "method": request.method,
        "path": request.url.path,
        "query_params": safe_q,
    }

    # Add auth info if available
    if hasattr(request.state, "user_id"):
        context["user_id"] = request.state.user_id
    if hasattr(request.state, "workspace_id"):
        context["workspace_id"] = request.state.workspace_id

    # Add client info
    if request.client:
        context["client_host"] = request.client.host
        context["client_port"] = request.client.port

    # Add headers (sanitized)
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        context["real_ip"] = forwarded_for.split(",")[0].strip()

    return context


# Response time tracking middleware
class ResponseTimeMiddleware(BaseHTTPMiddleware):  # type: ignore[misc]
    """Middleware to track response times."""

    def __init__(self, app: object, metrics: MetricsStore | None = None) -> None:
        super().__init__(app)
        self.metrics = metrics or get_metrics()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Response],
    ) -> Response:
        start_time = asyncio.get_event_loop().time()
        response = await call_next(request)
        duration_ms = (asyncio.get_event_loop().time() - start_time) * 1000

        # Track metrics
        endpoint = request.url.path
        method = request.method
        status_code = response.status_code

        await self.metrics.histogram(
            "http.request.duration",
            duration_ms,
            tags={"endpoint": endpoint, "method": method},
        )
        await self.metrics.increment(
            "http.request.count",
            tags={"endpoint": endpoint, "method": method, "status": str(status_code)},
        )

        return response
