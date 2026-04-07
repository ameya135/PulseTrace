from __future__ import annotations

import uuid
from dataclasses import dataclass, field


@dataclass
class TraceContext:
    trace_id: uuid.UUID = field(default_factory=uuid.uuid4)
    span_id: uuid.UUID = field(default_factory=uuid.uuid4)
    session_id: uuid.UUID = field(default_factory=uuid.uuid4)
    parent_span_id: uuid.UUID | None = None

    def traceparent(self) -> str:
        """W3C traceparent header value."""
        return f"00-{self.trace_id.hex}-{self.span_id.hex[:16]}-01"

    def child(self) -> TraceContext:
        """Create a child context inheriting trace_id and session_id."""
        return TraceContext(
            trace_id=self.trace_id,
            span_id=uuid.uuid4(),
            session_id=self.session_id,
            parent_span_id=self.span_id,
        )

    @classmethod
    def from_traceparent(cls, header: str, session_id: uuid.UUID | None = None) -> TraceContext:
        """Parse W3C traceparent header."""
        parts = header.split("-")
        if len(parts) != 4 or parts[0] != "00":
            raise ValueError(f"Invalid traceparent: {header}")
        # W3C parent-id is 8 bytes (16 hex). Store as UUID with those bytes in the high 8 bytes
        # so traceparent() round-trips: span_id.hex[:16] == parts[2].
        parent_hex = parts[2]
        if len(parent_hex) != 16:
            raise ValueError(f"Invalid traceparent parent id length: {header}")
        parent_bytes = bytes.fromhex(parent_hex)
        parent_uuid = uuid.UUID(bytes=parent_bytes + bytes(8))

        return cls(
            trace_id=uuid.UUID(parts[1]),
            span_id=uuid.uuid4(),
            session_id=session_id or uuid.uuid4(),
            parent_span_id=parent_uuid,
        )
