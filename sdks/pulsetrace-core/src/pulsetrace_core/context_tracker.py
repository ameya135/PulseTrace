from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pulsetrace_core.exporter import SpanExporter
from pulsetrace_core.models import ContextEvent


class ContextTracker:
    """Tracks shared state access for debugging and pattern detection."""

    # Automatic redaction patterns
    REDACTION_PATTERNS = {
        "email": re.compile(r"[\w\.-]+@[\w\.-]+\.\w+"),
        "api_key": re.compile(r"(?:api[_-]?key|apikey|secret)[\s=:]+([\w-]+)", re.IGNORECASE),
        "credit_card": re.compile(r"\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}"),
        "password": re.compile(r"password[\s=:]+[^\s]+", re.IGNORECASE),
    }

    def __init__(
        self,
        exporter: SpanExporter,
        redact_callback: Callable[[Any], Any] | None = None,
        max_value_size_mb: int = 1,
    ) -> None:
        self._exporter = exporter
        self._redact_callback = redact_callback
        self._max_value_size = max_value_size_mb * 1024 * 1024  # Convert to bytes
        self._context_events: list[ContextEvent] = []
        self._context_snapshot: dict[str, Any] = {}

    def _redact_value(self, value: Any, skip_auto_redaction: bool = False) -> tuple[Any, bool]:  # noqa: ANN401
        """Apply redaction to value. Returns (redacted_value, was_redacted)."""
        # Apply user callback first if provided
        if self._redact_callback is not None and not skip_auto_redaction:
            value = self._redact_callback(value)  # noqa: ANN401
            # Skip automatic redaction if callback was applied
            return value, True  # noqa: ANN401

        if isinstance(value, str | int | float | bool):
            return self._redact_primitive(value)
        if isinstance(value, dict):
            return self._redact_dict(value)
        if isinstance(value, list):
            return self._redact_list(value)
        return value, False  # noqa: ANN401

    def _redact_primitive(self, value: Any) -> tuple[Any, bool]:  # noqa: ANN401
        """Redact primitive values (strings, numbers, etc.)."""
        if not isinstance(value, str):
            return value, False  # noqa: ANN401

        str_value = str(value)
        redacted = str_value

        for name, pattern in self.REDACTION_PATTERNS.items():
            if pattern.search(redacted):
                redacted = pattern.sub("[REDACTED_" + name.upper() + "]", redacted)
                return redacted, True

        return redacted, False  # noqa: ANN401

    def _redact_dict(self, value: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Recursively redact dictionary values."""
        redacted_dict = {}
        any_redacted = False

        for key, val in value.items():
            # First check if the key itself is a sensitive key
            key_lower = key.lower()
            sensitive_keywords = ["api_key", "apikey", "secret", "password", "token"]
            if any(sensitive in key_lower for sensitive in sensitive_keywords):
                redacted_dict[key] = "[REDACTED_SENSITIVE]"
                any_redacted = True
            else:
                redacted_val, was_redacted = self._redact_value(val)
                redacted_dict[key] = redacted_val
                if was_redacted:
                    any_redacted = True

        return redacted_dict, any_redacted

    def _redact_list(self, value: list[Any]) -> tuple[list[Any], bool]:
        """Recursively redact list items."""
        redacted_list = []
        any_redacted = False

        for item in value:
            redacted_item, was_redacted = self._redact_value(item)
            redacted_list.append(redacted_item)
            if was_redacted:
                any_redacted = True

        return redacted_list, any_redacted

    def track_write(
        self, context_key: str, value: Any, agent_id: str, span_id: UUID | None = None
    ) -> None:  # noqa: ANN401
        """Track a context write operation."""
        value_size = self._compute_size(value)  # noqa: ANN401

        # Truncate large values
        if value_size > self._max_value_size:
            redacted_value = {
                "__truncated__": True,
                "__original_size_bytes__": value_size,
                "__hash__": self._compute_hash(value),
                "__message__": "Value too large for full capture",
            }
            value_preview = (
                f"[TRUNCATED: {value_size} bytes → hash: {self._compute_hash(value)[:16]}...]"
            )
        else:
            redacted_value, _ = self._redact_value(value)
            value_preview = self._create_preview(redacted_value)

        value_hash = self._compute_hash(value)

        event = ContextEvent(
            event_id=uuid4(),
            span_id=span_id or uuid4(),
            event_type="context_write",
            context_key=context_key,
            agent_id=agent_id,
            timestamp=datetime.now(UTC),
            value_hash=value_hash,
            value_preview=value_preview,
            value_size_bytes=min(value_size, int(self._max_value_size)),
            found=True,
        )

        self._context_events.append(event)
        # Store redacted/safe projection only (never raw secrets)
        self._context_snapshot[context_key] = redacted_value

    def track_read(
        self, context_key: str, agent_id: str, found: bool, span_id: UUID | None = None
    ) -> None:
        """Track a context read operation."""
        event = ContextEvent(
            event_id=uuid4(),
            span_id=span_id or uuid4(),
            event_type="context_read" if found else "context_miss",
            context_key=context_key,
            agent_id=agent_id,
            timestamp=datetime.now(UTC),
            found=found,
        )

        self._context_events.append(event)

    def get_context_snapshot(self) -> dict[str, Any]:
        """Get current context snapshot."""
        return self._context_snapshot.copy()

    def get_context_events(self) -> list[ContextEvent]:
        """Get all tracked context events."""
        return self._context_events.copy()

    def _compute_hash(self, value: Any) -> str:  # noqa: ANN401
        """Compute SHA-256 hash of value for change detection."""
        import json

        value_str = json.dumps(value, default=str, sort_keys=True)
        return hashlib.sha256(value_str.encode()).hexdigest()

    def _create_preview(self, value: Any) -> str:  # noqa: ANN401
        """Create first 100 characters preview of value."""
        value_str = str(value)
        return value_str[:100] + "..." if len(value_str) > 100 else value_str

    def _compute_size(self, value: Any) -> int:  # noqa: ANN401
        """Compute approximate size of value in bytes."""
        import json

        value_str = json.dumps(value, default=str)
        return len(value_str.encode())
