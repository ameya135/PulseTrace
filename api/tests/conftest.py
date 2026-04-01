from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    from api.db import get_db
    from api.main import create_app

    app = create_app()

    async def mock_db() -> AsyncGenerator[Any, None]:
        session = AsyncMock()
        # Default: empty results
        mock_result = MagicMock()
        mock_result.scalar.return_value = 0
        mock_result.scalars.return_value.all.return_value = []
        mock_result.mappings.return_value.one_or_none.return_value = None
        mock_result.mappings.return_value.one.return_value = {
            "total_evaluations": 0,
            "llm_free_count": 0,
            "pass_count": 0,
            "warn_count": 0,
            "fail_count": 0,
            "avg_latency_ms": 0.0,
        }
        mock_result.__iter__ = MagicMock(return_value=iter([]))
        session.execute = AsyncMock(return_value=mock_result)
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c

    app.dependency_overrides.clear()
