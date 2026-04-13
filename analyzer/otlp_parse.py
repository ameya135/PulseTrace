"""Map Redis / OTLP JSON span payloads (as published by collector-go) to DB-ready rows."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid5

logger = logging.getLogger(__name__)

# Deterministic synthetic session ids when OTLP lacks pt.session.id (e.g. OpenAI events).
_SYNTHETIC_SESSION_NS = UUID("018e5c6b-0a0a-7e00-8000-000000000001")


def synthetic_session_id_from_trace(trace_id: UUID) -> UUID:
    return uuid5(_SYNTHETIC_SESSION_NS, str(trace_id))


def normalize_trace_key(trace_id: object) -> str | None:
    """Canonical ``str(UUID)`` for OTLP hex trace ids (32 hex chars, with or without dashes)."""
    if trace_id is None:
        return None
    s = str(trace_id).replace("-", "").lower()
    if not s:
        return None
    if len(s) < 32:
        s = s.zfill(32)
    else:
        s = s[:32]
    try:
        return str(UUID(s))
    except ValueError:
        return None


def _get_attr(span: dict[str, Any], key: str) -> str | None:
    attrs = span.get("attributes", [])
    if not isinstance(attrs, list):
        return None
    for attr in attrs:
        if not isinstance(attr, dict) or attr.get("key") != key:
            continue
        val = attr.get("value", {})
        if isinstance(val, dict):
            if "stringValue" in val:
                return str(val["stringValue"])
            if "intValue" in val:
                return str(val["intValue"])
            if "doubleValue" in val:
                return str(val["doubleValue"])
    return None


def _attrs_to_otel_json(span: dict[str, Any]) -> str:
    """Flatten OTLP attributes to a JSON object for otel_attributes JSONB."""
    out: dict[str, str] = {}
    attrs = span.get("attributes", [])
    if not isinstance(attrs, list):
        return "{}"
    for attr in attrs:
        if not isinstance(attr, dict):
            continue
        k = attr.get("key")
        if not k:
            continue
        val = attr.get("value", {})
        if isinstance(val, dict):
            if "stringValue" in val:
                out[str(k)] = str(val["stringValue"])
            elif "intValue" in val:
                out[str(k)] = str(val["intValue"])
            elif "doubleValue" in val:
                out[str(k)] = str(val["doubleValue"])
    return json.dumps(out)


def _hex_to_uuid(hex_str: str | None, *, kind: str) -> UUID | None:
    if not hex_str or not str(hex_str).strip():
        return None
    h = str(hex_str).strip().lower().replace("-", "")
    if len(h) == 32:
        return UUID(h)
    if len(h) == 16:
        return UUID(h.zfill(32))
    try:
        return UUID(h.zfill(32)[:32])
    except ValueError:
        logger.warning("Invalid %s hex: %s", kind, hex_str)
        return None


def _nano_to_dt(nano: object) -> datetime | None:
    if nano is None:
        return None
    if isinstance(nano, bool):  # bool is a subclass of int
        return None
    if isinstance(nano, int):
        n = nano
    elif isinstance(nano, float):
        try:
            n = int(nano)
        except (TypeError, ValueError):
            return None
    elif isinstance(nano, str):
        try:
            n = int(nano.strip(), 10)
        except (TypeError, ValueError):
            return None
    else:
        return None
    if n <= 0:
        return None
    return datetime.fromtimestamp(n / 1e9, tz=UTC)


def parse_otlp_span_to_row(span: dict[str, Any]) -> dict[str, Any] | None:
    """
    Build kwargs for spans INSERT from OTLP-style span dict (as stored in Redis).

    Returns None if required fields are missing.
    """
    trace_id = _hex_to_uuid(span.get("traceId"), kind="traceId")
    span_id = _hex_to_uuid(span.get("spanId"), kind="spanId")
    if trace_id is None or span_id is None:
        return None

    parent_raw = span.get("parentSpanId")
    parent_span_id = _hex_to_uuid(str(parent_raw), kind="parentSpanId") if parent_raw else None

    session_s = _get_attr(span, "pt.session.id") or span.get("session_id")
    if not session_s:
        session_id = synthetic_session_id_from_trace(trace_id)
        logger.warning(
            "Span missing pt.session.id; using synthetic session %s for trace %s",
            session_id,
            trace_id,
        )
    else:
        try:
            session_id = UUID(session_s.strip())
        except ValueError:
            logger.warning(
                "Invalid session UUID %s; using synthetic for trace %s", session_s, trace_id
            )
            session_id = synthetic_session_id_from_trace(trace_id)

    agent_id = _get_attr(span, "pt.agent.id") or span.get("agent_id") or ""
    agent_name_attr = _get_attr(span, "pt.agent.name")
    framework = _get_attr(span, "pt.agent.framework") or "unknown"

    name = str(span.get("name", ""))
    if "." in name:
        name_part, operation_type = name.rsplit(".", 1)
    else:
        name_part, operation_type = name, "unknown"

    if not agent_id:
        agent_id = name_part or "unknown"
    agent_name = agent_name_attr or name_part or agent_id

    agent_role = _get_attr(span, "pt.agent.role")

    start_time = _nano_to_dt(span.get("startTimeUnixNano"))
    if start_time is None:
        start_time = datetime.now(tz=UTC)

    end_time = _nano_to_dt(span.get("endTimeUnixNano"))
    duration_ms = None
    if end_time is not None and start_time is not None:
        duration_ms = (end_time - start_time).total_seconds() * 1000.0

    st = span.get("status")
    code = 1
    if isinstance(st, dict):
        code = int(st.get("code", 1))
    elif isinstance(st, int):
        code = int(st)
    status = "error" if code == 2 else "ok"

    model = _get_attr(span, "gen_ai.request.model") or None
    in_tok_s = _get_attr(span, "gen_ai.usage.input_tokens")
    out_tok_s = _get_attr(span, "gen_ai.usage.output_tokens")
    input_tokens = int(in_tok_s) if in_tok_s and in_tok_s.isdigit() else None
    output_tokens = int(out_tok_s) if out_tok_s and out_tok_s.isdigit() else None

    cost_s = _get_attr(span, "pt.cost.usd")
    cost_usd = None
    if cost_s:
        try:
            cost_usd = float(cost_s)
        except ValueError:
            pass

    otel_json = _attrs_to_otel_json(span)

    return {
        "span_id": span_id,
        "trace_id": trace_id,
        "parent_span_id": parent_span_id,
        "session_id": session_id,
        "agent_id": agent_id,
        "agent_name": agent_name,
        "agent_role": agent_role,
        "framework": framework,
        "operation_type": operation_type,
        "start_time": start_time,
        "end_time": end_time,
        "duration_ms": duration_ms,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "model": model,
        "cost_usd": cost_usd,
        "status": status,
        "error_message": None,
        "otel_attributes": otel_json,
    }
