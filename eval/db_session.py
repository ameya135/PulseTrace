"""Async SQLAlchemy session for eval services (no dependency on ``api`` package)."""

from __future__ import annotations

import os

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker


def _normalize_async_db_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


_FALLBACK = "postgresql+asyncpg://pulse:pulse@timescaledb:5432/pulsetrace"
DATABASE_URL = _normalize_async_db_url(
    os.getenv("PULSETRACE_DB_URL", _FALLBACK) or _FALLBACK,
)

engine = create_async_engine(DATABASE_URL, pool_size=5, max_overflow=10)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)  # type: ignore[call-overload]
