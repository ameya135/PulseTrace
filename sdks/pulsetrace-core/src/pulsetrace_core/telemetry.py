"""Opt-in anonymous installation telemetry (no trace or payload data)."""

from __future__ import annotations

import hashlib
import os
import platform
import time
from typing import Any

# Payload shape: {installation_id, version, eval_tier_max, framework_sdks}
# Frequency: at most once per TELEMETRY_INTERVAL_SECS per process.

_TELEMETRY_INTERVAL_SECS = 7 * 24 * 3600
_last_sent: float | None = None


def _installation_id() -> str:
    raw = f"{platform.node()}:{platform.system()}:{platform.machine()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def maybe_send_telemetry() -> None:
    """Fire-and-forget weekly ping when enabled. Safe to call on startup."""
    if os.getenv("PULSETRACE_TELEMETRY_ENABLED", "true").lower() not in ("1", "true", "yes"):
        return
    global _last_sent
    now = time.time()
    if _last_sent is not None and now - _last_sent < _TELEMETRY_INTERVAL_SECS:
        return
    url = os.getenv("PULSETRACE_TELEMETRY_URL", "").strip()
    if not url:
        return
    try:
        import urllib.error
        import urllib.request

        payload: dict[str, Any] = {
            "installation_id": _installation_id(),
            "version": os.getenv("PULSETRACE_VERSION", "0.0.0"),
            "eval_tier_max": int(os.getenv("PULSETRACE_EVAL_TIER_MAX", "2")),
            "framework_sdks": os.getenv("PULSETRACE_FRAMEWORK_SDKS", "").split(",")
            if os.getenv("PULSETRACE_FRAMEWORK_SDKS")
            else [],
        }
        import json

        body = json.dumps(payload).encode()
        req = urllib.request.Request(  # noqa: S310
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
            if 200 <= resp.status < 300:
                _last_sent = now
    except (urllib.error.URLError, TimeoutError, OSError):
        pass
