from __future__ import annotations

import hashlib
import json
from typing import Any


def compute_state_hash(state: dict[str, Any]) -> str:
    """SHA-256 hash of agent_id + operation_type + output_payload."""
    canonical = json.dumps(
        {
            "agent_id": state.get("agent_id", ""),
            "op": state.get("op", ""),
            "output": state.get("output", ""),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def detect_stall(recent_hashes: list[str], threshold: int = 3) -> bool:
    """Returns True if the last N hashes are all identical."""
    if len(recent_hashes) < threshold:
        return False
    return len(set(recent_hashes[-threshold:])) == 1
