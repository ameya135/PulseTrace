from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

# Set before any `import api.auth` so module-level JWT_SECRET / Stripe flags bind correctly.
os.environ.setdefault(
    "PULSETRACE_JWT_SECRET",
    "pytest-jwt-secret-must-be-long-enough-for-hs256-tests-ok",
)
os.environ.setdefault("PULSETRACE_API_KEY", "pytest-api-key")
os.environ.setdefault("PULSETRACE_STRIPE_ALLOW_UNSIGNED_WEBHOOKS", "true")
os.environ.setdefault("PULSETRACE_DB_DISABLE_POOL", "true")


@pytest.fixture(autouse=True)
def _no_slim_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PULSETRACE_SLIM_MODE", raising=False)


@pytest.fixture
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[AsyncClient, None]:
    monkeypatch.setenv("PULSETRACE_API_KEY", "pytest-api-key")
    monkeypatch.delenv("PULSETRACE_SLIM_MODE", raising=False)
    from api.db import get_db
    from api.main import create_app

    app = create_app()

    async def mock_db() -> AsyncGenerator[Any, None]:
        session = AsyncMock()

        def make_mock_result(rows: list[Any] | None = None, scalar_val: int = 0) -> MagicMock:
            mock_result = MagicMock()
            mock_result.scalar.return_value = scalar_val
            mock_result.scalars.return_value.all.return_value = []
            mock_result.mappings.return_value.one_or_none.return_value = None
            mock_result.mappings.return_value.one.return_value = {
                "total_evaluations": 0,
                "llm_free_count": 0,
                "pass_count": 0,
                "warn_count": 0,
                "fail_count": 0,
                "avg_latency_ms": None,
            }
            # Make the result iterable — each item has ._mapping
            mock_rows = rows or []
            mock_result.__iter__ = MagicMock(return_value=iter(mock_rows))
            return mock_result

        session.execute = AsyncMock(return_value=make_mock_result())
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": os.environ["PULSETRACE_API_KEY"]},
    ) as c:
        yield c

    app.dependency_overrides.clear()
