"""Model bundle version + checksum (Redis `pt:kv:model_bundle_version`)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Protocol


class _Redis(Protocol):
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str) -> None: ...


MODEL_BUNDLE_KEY = "pt:kv:model_bundle_version"


def get_expected_bundle_version(redis: _Redis | None = None) -> str | None:
    if redis is not None:
        return redis.get(MODEL_BUNDLE_KEY)
    return os.getenv("PULSETRACE_MODEL_BUNDLE_VERSION")


def verify_model_bundle_checksum(bundle_dir: Path, expected_sha256_hex: str) -> bool:
    """Return True if concatenated file hashes match expected SHA-256 hex."""
    if not bundle_dir.is_dir():
        return False
    h = hashlib.sha256()
    for p in sorted(bundle_dir.rglob("*")):
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest().lower() == expected_sha256_hex.lower().strip()
