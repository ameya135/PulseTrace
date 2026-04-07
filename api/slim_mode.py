"""PULSETRACE_SLIM_MODE — block external integrations and Tier 4 LLM egress."""

from __future__ import annotations

import os


def is_slim_mode() -> bool:
    return os.getenv("PULSETRACE_SLIM_MODE", "").lower() in ("1", "true", "yes")


def validate_slim_mode_at_startup() -> None:
    """Fail fast if SLIM_MODE is incompatible with configured external services."""
    if not is_slim_mode():
        return
    problems: list[str] = []
    if os.getenv("STRIPE_SECRET_KEY", "").strip():
        problems.append("STRIPE_SECRET_KEY must be unset when PULSETRACE_SLIM_MODE=true")
    if os.getenv("PULSETRACE_STRIPE_SECRET_KEY", "").strip():
        problems.append("PULSETRACE_STRIPE_SECRET_KEY must be unset when PULSETRACE_SLIM_MODE=true")
    # Telemetry URL to non-loopback would be blocked — warn only
    telem = os.getenv("PULSETRACE_TELEMETRY_URL", "").strip()
    if telem and "127.0.0.1" not in telem and "localhost" not in telem:
        problems.append("PULSETRACE_TELEMETRY_URL must point to localhost in SLIM_MODE or be unset")
    if problems:
        raise RuntimeError("SLIM_MODE validation failed: " + "; ".join(problems))
