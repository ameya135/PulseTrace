from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from api.main import create_app


@pytest.mark.asyncio
async def test_internal_kpi_requires_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_API_KEY", "k")
    monkeypatch.setenv("PULSETRACE_API_KEY_ROLE", "viewer")
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": "k"},
    ) as client:
        r = await client.get("/api/v1/internal/kpi")
        assert r.status_code == 403


@pytest.mark.asyncio
async def test_internal_kpi_ok_for_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_API_KEY", "k2")
    monkeypatch.setenv("PULSETRACE_API_KEY_ROLE", "admin")
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": "k2"},
    ) as client:
        r = await client.get("/api/v1/internal/kpi")
        assert r.status_code == 200
        data = r.json()
        assert "github_stars" in data
