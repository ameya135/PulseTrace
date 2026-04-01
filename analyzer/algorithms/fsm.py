from __future__ import annotations

from enum import Enum


class SessionState(str, Enum):
    ACTIVE = "active"
    DEGRADING = "degrading"
    STALLED = "stalled"
    RECOVERING = "recovering"
    TERMINATED = "terminated"


class SessionFSM:
    """
    State machine tracking session-level health.
    Transitions triggered by CUSUM-based signal changes.
    """

    def __init__(self) -> None:
        self._state = SessionState.ACTIVE

    @property
    def state(self) -> SessionState:
        return self._state

    def on_quality_drop(self) -> None:
        if self._state in (SessionState.ACTIVE, SessionState.RECOVERING):
            self._state = SessionState.DEGRADING

    def on_stall_detected(self) -> None:
        self._state = SessionState.STALLED

    def on_quality_recover(self) -> None:
        if self._state in (SessionState.DEGRADING, SessionState.STALLED):
            self._state = SessionState.RECOVERING

    def on_session_end(self) -> None:
        self._state = SessionState.TERMINATED
