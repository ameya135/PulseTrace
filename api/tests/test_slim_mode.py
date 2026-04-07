"""PULSETRACE_SLIM_MODE startup validation."""

from __future__ import annotations

import pytest

from api.slim_mode import validate_slim_mode_at_startup


def test_slim_mode_rejects_stripe_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_SLIM_MODE", "true")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_xxx")
    with pytest.raises(RuntimeError, match="SLIM_MODE"):
        validate_slim_mode_at_startup()


def test_slim_mode_ok_when_clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PULSETRACE_SLIM_MODE", "true")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("PULSETRACE_STRIPE_SECRET_KEY", raising=False)
    validate_slim_mode_at_startup()
