from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.middleware import APIKeyMiddleware
from api.routers import (
    agents,
    alerts,
    billing,
    circuit_breakers,
    evaluations,
    health,
    sessions,
    traces,
)
from api.websockets import handlers as ws_handlers


def create_app() -> FastAPI:
    app = FastAPI(title="PulseTrace API", version="0.1.0", docs_url="/api/docs")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if os.getenv("PULSETRACE_API_KEY"):
        app.add_middleware(APIKeyMiddleware)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(traces.router, prefix="/api/v1")
    app.include_router(sessions.router, prefix="/api/v1")
    app.include_router(agents.router, prefix="/api/v1")
    app.include_router(evaluations.router, prefix="/api/v1")
    app.include_router(alerts.router, prefix="/api/v1")
    app.include_router(circuit_breakers.router, prefix="/api/v1")
    app.include_router(billing.router, prefix="/api/v1")
    app.include_router(ws_handlers.router)
    return app


app = create_app()
