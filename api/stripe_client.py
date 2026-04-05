from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from typing import Any

import httpx

STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
STRIPE_API_BASE = "https://api.stripe.com/v1"

_DEV_MODE = not STRIPE_SECRET_KEY


class StripeClient:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            base_url=STRIPE_API_BASE,
            headers={"Authorization": f"Bearer {STRIPE_SECRET_KEY}"},
            timeout=30.0,
        )

    async def create_checkout_session(
        self,
        workspace_id: str,
        price_id: str,
        success_url: str,
        cancel_url: str,
    ) -> dict[str, Any]:
        if _DEV_MODE:
            return {
                "url": f"https://checkout.stripe.dev/mock?workspace={workspace_id}",
                "id": f"cs_dev_{workspace_id[:8]}",
            }
        data = {
            "mode": "subscription",
            "price": price_id,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "metadata[workspace_id]": workspace_id,
        }
        resp = await self._client.post("/checkout/sessions", data=data)
        resp.raise_for_status()
        session = resp.json()
        return {"url": session["url"], "id": session["id"]}

    async def handle_webhook(self, payload: bytes, signature: str) -> dict[str, Any]:
        if _DEV_MODE:
            body = json.loads(payload)
            return {"event_type": body.get("type", "unknown"), "processed": True}

        if not STRIPE_WEBHOOK_SECRET:
            raise ValueError("STRIPE_WEBHOOK_SECRET not configured")

        if not self._verify_signature(payload, signature):
            raise ValueError("Invalid webhook signature")

        event = json.loads(payload)
        return {
            "event_type": event.get("type", "unknown"),
            "data": event.get("data", {}),
            "processed": True,
        }

    async def get_subscription(self, subscription_id: str) -> dict[str, Any]:
        if _DEV_MODE:
            return {
                "id": subscription_id,
                "status": "active",
                "current_period_start": int(time.time()),
                "current_period_end": int(time.time()) + 2592000,
            }
        resp = await self._client.get(f"/subscriptions/{subscription_id}")
        resp.raise_for_status()
        return dict(resp.json())

    def _verify_signature(self, payload: bytes, signature: str) -> bool:
        parts = signature.split(",")
        sig_map: dict[str, str] = {}
        for part in parts:
            k, _, v = part.partition("=")
            sig_map[k.strip()] = v.strip()

        timestamp = sig_map.get("t", "")
        expected_sig = sig_map.get("v1", "")

        signed_payload = f"{timestamp}.{payload.decode()}".encode()
        computed = hmac.new(
            STRIPE_WEBHOOK_SECRET.encode(),
            signed_payload,
            hashlib.sha256,
        ).hexdigest()

        return hmac.compare_digest(computed, expected_sig)

    async def close(self) -> None:
        await self._client.aclose()


stripe_client = StripeClient()
