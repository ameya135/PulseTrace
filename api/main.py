from __future__ import annotations

from fastapi import FastAPI

from api.middleware import (
    APIKeyMiddleware,
    ResponseTimeMiddleware,
    SecurityHeadersMiddleware,
)
from api.routers import (
    billing,
    circuit_breakers,
    eval,
    status,
    traces,
    users,
)

app = FastAPI(
    title="PulseTrace API",
    description="Multi-Agent Observability Platform - Cost-Efficient Hybrid Evaluation",
    version="1.0.0",
)

# Global middleware instances
api_key_middleware = APIKeyMiddleware()
response_time_middleware = ResponseTimeMiddleware()
security_headers_middleware = SecurityHeadersMiddleware()

# Register middlewares (order matters!)
app.add_middleware(api_key_middleware)
app.add_middleware(security_headers_middleware)
app.add_middleware(response_time_middleware)

# Health check endpoint
@app.get("/api/v1/health")
async def health_check() -> dict[str, str]:
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "pulsetrace-api",
        "version": "1.0.0",
    }

# Status endpoint
@app.get("/api/v1/status")
async def status_check() -> dict[str, Any]:
    """Status check endpoint."""
    return {
        "status": "operational",
        "services": {
            "api": "operational",
            "database": "operational",
            "redis": "operational",
            "eval_tier1": "operational",
            "eval_tier2": "operational",
            "eval_tier3": "operational",
            "eval_tier4": "operational",
        },
    }

# Include routers
app.include_router(billing.router, prefix="/api/v1/billing", tags=["billing"])
app.include_router(circuit_breakers.router, prefix="/api/v1", tags=["circuit-breakers"])
app.include_router(eval.router, prefix="/api/v1", tags=["eval"])
app.include_router(status.router, prefix="/api/v1", tags=["status"])
app.include_router(traces.router, prefix="/api/v1", tags=["traces"])
app.include_router(users.router, prefix="/api/v1", tags=["users"])

# CORS middleware (placeholder - configure as needed)
# from fastapi.middleware.cors import CORSMiddleware
# app.add_middleware(
#     CORSMiddleware(
#         allow_origins=["*"],
#         allow_credentials=True,
#         allow_methods=["*"],
#         allow_headers=["*"],
#     )
# )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
