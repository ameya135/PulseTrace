"""RBAC: API key role vs route requirements."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from api.main import create_app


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
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"X-API-Key": "k-admin"},
    ) as client:
        resp = await client.post(
            "/api/v1/aispm/policies",
            json={
                "name": "p1",
                "max_risk_score": 100.0,
                "action": "halt",
            },
        )
        assert resp.status_code == 201
        assert "policy_id" in resp.json()
