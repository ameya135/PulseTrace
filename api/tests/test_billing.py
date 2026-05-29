from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient


class _AttrDict(dict):
    def __getattr__(self, key: str) -> Any:  # noqa: ANN401
        try:
            return self[key]
        except KeyError:
            raise AttributeError(key) from None


def _make_mock_result(
    rows: list[Any] | None = None,
    scalar_val: Any = None,  # noqa: ANN401
    mappings_data: dict[str, Any] | None = None,
) -> MagicMock:
    mock_result = MagicMock()
    mock_result.scalar.return_value = scalar_val
    mock_result.scalars.return_value.all.return_value = rows or []
    mock_result.__iter__ = MagicMock(return_value=iter(rows or []))

    mapping = _AttrDict(mappings_data) if mappings_data else None
    mock_result.mappings.return_value.one_or_none.return_value = mapping
    mock_result.mappings.return_value.one.return_value = mapping or _AttrDict({})
    return mock_result


@pytest.fixture
def billing_client():  # noqa: ANN201
    from api.db import get_db
    from api.main import create_app

    app = create_app()

    def mock_db():  # noqa: ANN202
        session = AsyncMock()

        def side_effect_fn(stmt, params=None):  # noqa: ANN001, ANN202
            stmt_str = str(stmt)
            if "INSERT INTO users" in stmt_str:
                return _make_mock_result()
            if "SELECT user_id FROM users WHERE email" in stmt_str:
                return _make_mock_result(scalar_val=None)
            if "SELECT user_id, email, password_hash, display_name FROM users" in stmt_str:
                return _make_mock_result(
                    mappings_data={
                        "user_id": uuid4(),
                        "email": "test@example.com",
                        "password_hash": "$2b$12$hashhashhashhashhashhashhashhashhashhashhashh",
                        "display_name": "Test User",
                    }
                )
            if "SELECT wm.workspace_id, wm.role" in stmt_str:
                return _make_mock_result(
                    mappings_data={
                        "workspace_id": uuid4(),
                        "role": "owner",
                    }
                )
            if "SELECT workspace_id, name, slug, plan" in stmt_str:
                return _make_mock_result(
                    mappings_data={
                        "workspace_id": str(uuid4()),
                        "name": "Test Workspace",
                        "slug": "test-ws",
                        "plan": "free",
                    }
                )
            if "SELECT workspace_id, name, slug, plan, stripe_customer_id" in stmt_str:
                return _make_mock_result(
                    mappings_data={
                        "workspace_id": str(uuid4()),
                        "name": "Test Workspace",
                        "slug": "test-ws",
                        "plan": "free",
                        "stripe_customer_id": None,
                        "created_at": "2026-01-01T00:00:00Z",
                        "updated_at": "2026-01-01T00:00:00Z",
                    }
                )
            if "INSERT INTO workspaces" in stmt_str:
                return _make_mock_result()
            if "INSERT INTO workspace_members" in stmt_str:
                return _make_mock_result()
            if "SELECT entry_id FROM waitlist WHERE email" in stmt_str:
                return _make_mock_result(scalar_val=None)
            if "INSERT INTO waitlist" in stmt_str:
                return _make_mock_result()
            if "UPDATE workspaces" in stmt_str:
                return _make_mock_result()
            if "SELECT plan FROM workspaces" in stmt_str:
                return _make_mock_result(mappings_data={"plan": "free"})
            if "COALESCE(SUM(count)" in stmt_str:
                return _make_mock_result(
                    mappings_data={
                        "span_ingested": 100,
                        "eval_run": 50,
                        "tier4_call": 10,
                    }
                )
            if "SELECT COALESCE(SUM(count), 0)" in stmt_str:
                return _make_mock_result(mappings_data={"total": 0})
            if "DATE(recorded_at)" in stmt_str:
                return _make_mock_result(rows=[])
            if "SELECT subscription_id" in stmt_str:
                return _make_mock_result(mappings_data=None)
            return _make_mock_result()

        session.execute = AsyncMock(side_effect=side_effect_fn)
        session.commit = AsyncMock()
        return session

    app.dependency_overrides[get_db] = mock_db

    transport = ASGITransport(app=app)
    client = AsyncClient(transport=transport, base_url="http://test")
    yield client

    app.dependency_overrides.clear()


class TestRegister:
    @pytest.mark.asyncio
    async def test_register_creates_user_and_workspace(self, billing_client: AsyncClient) -> None:
        resp = await billing_client.post(
            "/api/v1/billing/auth/register",
            json={
                "email": "newuser@example.com",
                "password": "Securepass123!",
                "display_name": "New User",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"  # noqa: S105


class TestLogin:
    @pytest.mark.asyncio
    async def test_login_returns_jwt(self, billing_client: AsyncClient) -> None:
        with patch("api.routers.billing.verify_password", return_value=True):
            resp = await billing_client.post(
                "/api/v1/billing/auth/login",
                json={"email": "test@example.com", "password": "Securepass123!"},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert "access_token" in data
            assert data["token_type"] == "bearer"  # noqa: S105

    @pytest.mark.asyncio
    async def test_login_invalid_credentials(self, billing_client: AsyncClient) -> None:
        with patch("api.routers.billing.verify_password", return_value=False):
            resp = await billing_client.post(
                "/api/v1/billing/auth/login",
                json={"email": "wrong@example.com", "password": "wrong"},
            )
            assert resp.status_code == 401


class TestProtectedEndpoints:
    @pytest.mark.asyncio
    async def test_protected_endpoint_requires_auth(self, billing_client: AsyncClient) -> None:
        resp = await billing_client.get("/api/v1/billing/workspace")
        assert resp.status_code == 403 or resp.status_code == 401


class TestUsage:
    @pytest.mark.asyncio
    async def test_usage_summary_returns_counts(self, billing_client: AsyncClient) -> None:
        from api.auth import create_access_token

        token = create_access_token(str(uuid4()), str(uuid4()), "owner")
        resp = await billing_client.get(
            "/api/v1/billing/usage",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "span_ingested" in data
        assert "eval_run" in data
        assert "tier4_call" in data


class TestCheckout:
    @pytest.mark.asyncio
    async def test_checkout_returns_session_for_owner(self, billing_client: AsyncClient) -> None:
        from api.auth import create_access_token

        workspace_id = str(uuid4())
        token = create_access_token(str(uuid4()), workspace_id, "owner")
        resp = await billing_client.post(
            "/api/v1/billing/checkout",
            json={
                "price_id": "price_test_pro_team",
                "success_url": "https://example.com/success",
                "cancel_url": "https://example.com/cancel",
            },
            headers={"Authorization": f"Bearer {token}"},
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["id"].startswith("cs_dev_")
        assert data["url"].startswith("https://checkout.stripe.dev/mock")


class TestPricing:
    @pytest.mark.asyncio
    async def test_pricing_tiers_are_public(self, billing_client: AsyncClient) -> None:
        resp = await billing_client.get("/api/v1/billing/pricing")
        assert resp.status_code == 200
        tiers = resp.json()
        assert len(tiers) >= 4
        plans = {t["plan"] for t in tiers}
        assert "free" in plans
        assert "pro_starter" in plans
        assert "pro_team" in plans
        assert "pro_enterprise" in plans


class TestWaitlist:
    @pytest.mark.asyncio
    async def test_waitlist_accepts_email(self, billing_client: AsyncClient) -> None:
        resp = await billing_client.post(
            "/api/v1/billing/waitlist",
            json={
                "email": "waitlist@example.com",
                "company": "Acme Corp",
                "plan_interest": "pro_team",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["email"] == "waitlist@example.com"
        assert data["status"] == "registered"


class TestWebhook:
    @pytest.mark.asyncio
    async def test_webhook_allows_unsigned_payload_only_when_enabled(
        self,
        billing_client: AsyncClient,
    ) -> None:
        payload = json.dumps({"type": "checkout.session.completed", "data": {}}).encode()
        resp = await billing_client.post(
            "/api/v1/billing/webhook",
            content=payload,
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": "t=12345,v1=abc123",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["processed"] is True

    @pytest.mark.asyncio
    async def test_webhook_rejects_invalid_signature_when_secret_configured(
        self,
        billing_client: AsyncClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test_secret")
        monkeypatch.setenv("PULSETRACE_STRIPE_ALLOW_UNSIGNED_WEBHOOKS", "false")
        payload = json.dumps({"type": "checkout.session.completed", "data": {}}).encode()

        resp = await billing_client.post(
            "/api/v1/billing/webhook",
            content=payload,
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": f"t={int(time.time())},v1=not-valid",
            },
        )

        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_webhook_accepts_valid_signature_when_secret_configured(
        self,
        billing_client: AsyncClient,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        secret = "whsec_test_secret"  # noqa: S105 - deterministic test secret
        monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)
        monkeypatch.setenv("PULSETRACE_STRIPE_ALLOW_UNSIGNED_WEBHOOKS", "false")
        payload = json.dumps({"type": "checkout.session.completed", "data": {}}).encode()
        timestamp = str(int(time.time()))
        signed_payload = f"{timestamp}.{payload.decode()}".encode()
        signature = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()

        resp = await billing_client.post(
            "/api/v1/billing/webhook",
            content=payload,
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": f"t={timestamp},v1={signature}",
            },
        )

        assert resp.status_code == 200
        assert resp.json()["processed"] is True


class TestQuota:
    @pytest.mark.asyncio
    async def test_check_quota_respects_plan_limits(self, billing_client: AsyncClient) -> None:
        from api.usage import check_quota

        db = AsyncMock()

        plan_result = MagicMock()
        plan_result.mappings.return_value.one_or_none.return_value = _AttrDict({"plan": "free"})

        usage_result = MagicMock()
        usage_result.mappings.return_value.one_or_none.return_value = _AttrDict({"total": 9_999})

        call_count = 0

        async def mock_execute(stmt, params=None):  # noqa: ANN001, ANN202
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return plan_result
            return usage_result

        db.execute = mock_execute
        db.commit = AsyncMock()

        result = await check_quota(db, str(uuid4()), "span_ingested")
        assert result is True

    @pytest.mark.asyncio
    async def test_check_quota_rejects_tier4_calls_on_free_plan(self) -> None:
        from api.usage import _plan_cache, check_quota

        _plan_cache.clear()
        db = AsyncMock()
        plan_result = MagicMock()
        plan_result.mappings.return_value.one_or_none.return_value = _AttrDict({"plan": "free"})
        usage_result = MagicMock()
        usage_result.mappings.return_value.one_or_none.return_value = _AttrDict({"total": 0})

        db.execute = AsyncMock(side_effect=[plan_result, usage_result])

        result = await check_quota(db, str(uuid4()), "tier4_call")

        assert result is False


class TestAuthMiddleware:
    @pytest.mark.asyncio
    async def test_protected_route_fails_closed_without_auth_config(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.delenv("PULSETRACE_API_KEY", raising=False)
        monkeypatch.delenv("PULSETRACE_JWT_SECRET", raising=False)
        monkeypatch.delenv("PULSETRACE_ALLOW_INSECURE_NO_AUTH", raising=False)

        from api.main import create_app

        app = create_app()
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/api/v1/traces")

        assert resp.status_code == 503

    @pytest.mark.asyncio
    async def test_protected_route_allows_explicit_insecure_dev_mode(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from api.db import get_db
        from api.main import create_app

        monkeypatch.delenv("PULSETRACE_API_KEY", raising=False)
        monkeypatch.delenv("PULSETRACE_JWT_SECRET", raising=False)
        monkeypatch.setenv("PULSETRACE_ALLOW_INSECURE_NO_AUTH", "true")

        app = create_app()

        async def mock_db():  # noqa: ANN202
            session = AsyncMock()
            count_result = _make_mock_result(scalar_val=0)
            rows_result = _make_mock_result(rows=[])
            session.execute = AsyncMock(side_effect=[count_result, rows_result])
            yield session

        app.dependency_overrides[get_db] = mock_db
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/api/v1/traces")

        app.dependency_overrides.clear()
        assert resp.status_code == 200
        assert resp.json()["items"] == []
