"""RBAC: API key role vs route requirements."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from api.db import get_db
from api.main import create_app


def _make_result(rows: list[dict[str, Any]] | None = None) -> MagicMock:
    result = MagicMock()
    mapped_rows = rows or []
    mappings = MagicMock()
    mappings.__iter__ = MagicMock(return_value=iter(mapped_rows))
    mappings.one.return_value = mapped_rows[0] if mapped_rows else {}
    result.mappings.return_value = mappings
    return result


@pytest.mark.asyncio
async def test_viewer_blocked_from_aispm_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_API_KEY", "k-viewer")
    monkeypatch.setenv("PULSETRACE_API_KEY_ROLE", "viewer")
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": "k-viewer"},
    ) as client:
        resp = await client.get("/api/v1/aispm/policies")
        assert resp.status_code == 403


@pytest.mark.asyncio
async def test_member_cannot_create_aispm_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_API_KEY", "k-member")
    monkeypatch.setenv("PULSETRACE_API_KEY_ROLE", "member")
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": "k-member"},
    ) as client:
        resp = await client.post(
            "/api/v1/aispm/policies",
            json={
                "name": "p1",
                "max_risk_score": 100.0,
                "action": "halt",
            },
        )
        assert resp.status_code == 403


@pytest.mark.asyncio
async def test_admin_can_create_aispm_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_API_KEY", "k-admin")
    monkeypatch.setenv("PULSETRACE_API_KEY_ROLE", "admin")
    policy_name = f"p1-{uuid4()}"
    app = create_app()

    async def mock_db() -> AsyncGenerator[Any, None]:
        session = AsyncMock()
        created_policy = {
            "policy_id": str(uuid4()),
            "name": policy_name,
            "max_risk_score": 100.0,
            "action": "halt",
            "max_tool_permissions": None,
            "allowed_scopes": None,
        }
        session.execute = AsyncMock(
            side_effect=[
                _make_result(),
                _make_result([]),
                _make_result([created_policy]),
            ]
        )
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_db
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": "k-admin"},
    ) as client:
        resp = await client.post(
            "/api/v1/aispm/policies",
            json={
                "name": policy_name,
                "max_risk_score": 100.0,
                "action": "halt",
            },
        )
        assert resp.status_code == 201
        assert "policy_id" in resp.json()
    app.dependency_overrides.clear()
