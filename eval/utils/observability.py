"""Lightweight structured logging for eval services (no FastAPI dependency)."""

from __future__ import annotations

import logging
from typing import Any


class StructuredLogger:
    """Pass-through logger that appends structured key=value context to messages."""

    def __init__(self, name: str) -> None:
        self._logger = logging.getLogger(name)

    def _fmt(self, msg: str, kwargs: dict[str, Any]) -> str:
        if not kwargs:
            return msg
        parts = ", ".join(f"{k}={v!r}" for k, v in kwargs.items())
        return f"{msg} | {parts}"

    def debug(self, msg: str, **kwargs: Any) -> None:
        self._logger.debug(self._fmt(msg, kwargs))

    def info(self, msg: str, **kwargs: Any) -> None:
        self._logger.info(self._fmt(msg, kwargs))

    def warning(self, msg: str, **kwargs: Any) -> None:
        self._logger.warning(self._fmt(msg, kwargs))

    def error(self, msg: str, exc_info: bool = False, **kwargs: Any) -> None:
        self._logger.error(self._fmt(msg, kwargs), exc_info=exc_info)
