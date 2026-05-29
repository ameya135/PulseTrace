from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.middleware import (
    APIKeyMiddleware,
    AuditMiddleware,
    ResponseTimeMiddleware,
    SecurityHeadersMiddleware,
)
from api.routers import (
    agents,
    aispm,
    alerts,
    analytics,
    audit,
    billing,
    circuit_breakers,
    context_events,
    evaluations,
    health,
    kpi,
    sessions,
    traces,
)
from api.slim_mode import validate_slim_mode_at_startup
from api.websockets import handlers as ws_handlers

logger = logging.getLogger(__name__)


async def _load_aispm_policies() -> None:
    try:
        from api.db import AsyncSessionLocal
        from api.routers.aispm import refresh_policy_engine

        async with AsyncSessionLocal() as db:
            await refresh_policy_engine(db)
    except Exception:
        logger.warning(
            "Could not load AISPM policies from DB (migrations applied?)",
            exc_info=True,
        )


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    del app
    await _load_aispm_policies()
    try:
        yield
    finally:
        from api.stripe_client import stripe_client

        await stripe_client.close()


def create_app() -> FastAPI:
    """Application factory for tests and production."""
    validate_slim_mode_at_startup()
    app = FastAPI(
        title="PulseTrace API",
        description="Multi-Agent Observability Platform - Cost-Efficient Hybrid Evaluation",
        version="1.0.0",
        lifespan=_lifespan,
    )

    app.add_middleware(APIKeyMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(ResponseTimeMiddleware)
    app.add_middleware(AuditMiddleware)

    app.include_router(billing.router, prefix="/api/v1/billing", tags=["billing"])
    app.include_router(aispm.router, prefix="/api/v1", tags=["aispm"])
    app.include_router(circuit_breakers.router, prefix="/api/v1", tags=["circuit-breakers"])
    app.include_router(context_events.router, prefix="/api/v1", tags=["context-events"])
    app.include_router(evaluations.router, prefix="/api/v1", tags=["evaluations"])
    app.include_router(health.router, prefix="/api/v1", tags=["health"])
    app.include_router(analytics.router, prefix="/api/v1", tags=["analytics"])
    app.include_router(traces.router, prefix="/api/v1", tags=["traces"])
    app.include_router(agents.router, prefix="/api/v1", tags=["agents"])
    app.include_router(sessions.router, prefix="/api/v1", tags=["sessions"])
    app.include_router(alerts.router, prefix="/api/v1", tags=["alerts"])
    app.include_router(audit.router, prefix="/api/v1", tags=["audit"])
    app.include_router(kpi.router, prefix="/api/v1", tags=["internal-kpi"])
    app.include_router(ws_handlers.router, prefix="/api/v1")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.main:app", host="0.0.0.0", port=8000)  # noqa: S104
