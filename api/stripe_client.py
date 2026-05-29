from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import time
from typing import Any
from uuid import uuid4

import httpx

STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
STRIPE_API_BASE = os.getenv("STRIPE_API_BASE", "https://api.stripe.com/v1")
_MAX_RETRIES = int(os.getenv("PULSETRACE_STRIPE_MAX_RETRIES", "3"))
_RETRY_BASE_SECONDS = float(os.getenv("PULSETRACE_STRIPE_RETRY_BASE_SECONDS", "0.5"))


def _stripe_webhook_secret() -> str:
    return os.getenv("STRIPE_WEBHOOK_SECRET", "")


def _allow_unsigned_webhooks() -> bool:
    # Only for explicit local testing — never enable in production.
    return os.getenv("PULSETRACE_STRIPE_ALLOW_UNSIGNED_WEBHOOKS", "").lower() in (
        "1",
        "true",
        "yes",
    )


class StripeClient:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            base_url=STRIPE_API_BASE,
            headers={"Authorization": f"Bearer {STRIPE_SECRET_KEY}"},
            timeout=30.0,
        )
        self._rate_limited_until = 0.0

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        if time.time() < self._rate_limited_until:
            raise RuntimeError("Stripe client is temporarily rate limited")

        last_exc: Exception | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = await self._client.request(method, path, **kwargs)
                if response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", "1"))
                    self._rate_limited_until = time.time() + retry_after
                    raise httpx.HTTPStatusError(
                        "Stripe rate limit exceeded",
                        request=response.request,
                        response=response,
                    )
                response.raise_for_status()
                return response
            except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                if attempt == _MAX_RETRIES - 1:
                    raise
                await asyncio.sleep(min(_RETRY_BASE_SECONDS * (2**attempt), 4.0))

        assert last_exc is not None
        raise last_exc

    async def create_checkout_session(
        self,
        workspace_id: str,
        price_id: str,
        success_url: str,
        cancel_url: str,
    ) -> dict[str, Any]:
        if not STRIPE_SECRET_KEY:
            return {
                "url": f"https://checkout.stripe.dev/mock?workspace={workspace_id}",
                "id": f"cs_dev_{workspace_id[:8]}",
            }
        data = {
            "mode": "subscription",
            "line_items[0][price]": price_id,
            "line_items[0][quantity]": "1",
            "success_url": success_url,
            "cancel_url": cancel_url,
            "metadata[workspace_id]": workspace_id,
        }
        resp = await self._request(
            "POST",
            "/checkout/sessions",
            data=data,
            headers={"Idempotency-Key": f"checkout-{workspace_id}-{price_id}-{uuid4()}"},
        )
        session = resp.json()
        return {"url": session["url"], "id": session["id"]}

    async def handle_webhook(self, payload: bytes, signature: str) -> dict[str, Any]:
        webhook_secret = _stripe_webhook_secret()
        if webhook_secret and self._verify_signature(payload, signature, webhook_secret):
            event = json.loads(payload)
            return {
                "event_type": event.get("type", "unknown"),
                "data": event.get("data", {}),
                "processed": True,
            }

        if _allow_unsigned_webhooks():
            body = json.loads(payload)
            return {"event_type": body.get("type", "unknown"), "processed": True}

        if not webhook_secret:
            raise ValueError("STRIPE_WEBHOOK_SECRET not configured")

        raise ValueError("Invalid webhook signature")

    async def get_subscription(self, subscription_id: str) -> dict[str, Any]:
        if not STRIPE_SECRET_KEY:
            return {
                "id": subscription_id,
                "status": "active",
                "current_period_start": int(time.time()),
                "current_period_end": int(time.time()) + 2592000,
            }
        resp = await self._request("GET", f"/subscriptions/{subscription_id}")
        return dict(resp.json())

    def _verify_signature(self, payload: bytes, signature: str, webhook_secret: str) -> bool:
        parts = signature.split(",")
        sig_map: dict[str, str] = {}
        for part in parts:
            k, _, v = part.partition("=")
            sig_map[k.strip()] = v.strip()

        timestamp = sig_map.get("t", "")
        expected_sig = sig_map.get("v1", "")

        try:
            ts_int = int(timestamp)
            if abs(int(time.time()) - ts_int) > 300:
                return False
        except ValueError:
            return False

        signed_payload = f"{timestamp}.{payload.decode()}".encode()
        computed = hmac.new(
            webhook_secret.encode(),
            signed_payload,
            hashlib.sha256,
        ).hexdigest()

        return hmac.compare_digest(computed, expected_sig)

    async def close(self) -> None:
        await self._client.aclose()


stripe_client = StripeClient()
