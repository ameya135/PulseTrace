from __future__ import annotations

import os
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

# Default matches Docker Compose host port (5433) for uvicorn on the host. In-container
# API sets PULSETRACE_DB_URL to timescaledb:5432 via compose env.
DATABASE_URL = os.getenv(
    "PULSETRACE_DB_URL",
    "postgresql+asyncpg://pulse:pulse@127.0.0.1:5433/pulsetrace",
)

if os.getenv("PULSETRACE_DB_DISABLE_POOL", "").lower() in {"1", "true", "yes"}:
    engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
else:
    engine = create_async_engine(DATABASE_URL, pool_size=10, max_overflow=20)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
