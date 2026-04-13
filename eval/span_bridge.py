"""Map Redis/collector span JSON to pulsetrace_core Span models."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pulsetrace_core.models import Span

logger = logging.getLogger(__name__)

_FRAMEWORKS = {"langgraph", "autogen", "crewai", "openai-agents", "mcp", "custom"}
_OPS = {
    "llm_call",
    "tool_call",
    "subagent_invocation",
    "handoff",
    "message_send",
    "message_receive",
    "state_update",
    "decision",
}


def _attr_map(attrs: list[dict[str, Any]] | Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if not isinstance(attrs, list):
        return out
    for a in attrs:
        if not isinstance(a, dict):
            continue
        k = a.get("key")
        val = a.get("value")
        if isinstance(val, dict) and "stringValue" in val:
            if isinstance(k, str):
                out[k] = str(val["stringValue"])
    return out


def _parent_uuid(raw: dict[str, Any]) -> UUID | None:
    ph = raw.get("parentSpanId") or raw.get("parent_span_id") or ""
    if not ph or not isinstance(ph, str):
        return None
    h = ph.strip().lower().replace("-", "")
    if len(h) < 16:
        return None
    try:
        return UUID(hex=h[:32].ljust(32, "0"))
    except ValueError:
        return None


def _otlp_status(raw: dict[str, Any]) -> tuple[str, str | None]:
    """Return (status, error_message) from OTLP status object or legacy int."""
    st = raw.get("status")
    if isinstance(st, dict):
        code = int(st.get("code", 1))
        if code == 2:
            msg = st.get("message")
            return "error", str(msg) if msg else None
        return "ok", None
    if isinstance(st, int):
        return ("error", None) if st == 2 else ("ok", None)
    return "ok", None


def _maybe_float(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def span_from_stream_dict(raw: dict[str, Any]) -> Span | None:
    """Best-effort conversion from collector OTLP-style JSON to ``Span``."""
    try:
        trace_hex = raw.get("traceId") or raw.get("trace_id", "")
        span_hex = raw.get("spanId") or raw.get("span_id", "")
        if len(trace_hex) < 32 or len(span_hex) < 16:
            return None
        trace_id = UUID(hex=trace_hex[:32])
        span_id = UUID(hex=span_hex[:32].ljust(32, "0"))

        amap = _attr_map(raw.get("attributes", []))
        session_s = amap.get("pt.session.id") or raw.get("session_id") or ""
        try:
            session_id = UUID(session_s) if session_s else UUID(int=0)
        except ValueError:
            session_id = UUID(int=0)

        agent_id = amap.get("pt.agent.id") or raw.get("agent_id") or "unknown"
        agent_name = amap.get("pt.agent.name") or raw.get("agent_name") or agent_id
        fw = amap.get("pt.agent.framework") or raw.get("framework") or "custom"
        if fw not in _FRAMEWORKS:
            fw = "custom"
        op = amap.get("pt.operation.type") or raw.get("operationType") or "llm_call"
        if op not in _OPS:
            op = "llm_call"

        start_ns = int(raw.get("startTimeUnixNano") or raw.get("start_time_unix_nano") or 0)
        start = datetime.fromtimestamp(start_ns / 1e9, tz=UTC) if start_ns else datetime.now(tz=UTC)
        end_ns = int(raw.get("endTimeUnixNano") or raw.get("end_time_unix_nano") or 0)
        end_time = datetime.fromtimestamp(end_ns / 1e9, tz=UTC) if end_ns else None
        duration_ms: float | None = None
        if start_ns and end_ns and end_ns >= start_ns:
            duration_ms = (end_ns - start_ns) / 1e6

        in_tok = _maybe_int(amap.get("gen_ai.usage.input_tokens"))
        out_tok = _maybe_int(amap.get("gen_ai.usage.output_tokens"))
        cost = _maybe_float(amap.get("pt.cost.usd"))
        status, err_msg = _otlp_status(raw)
        parent_span_id = _parent_uuid(raw)

        return Span(
            span_id=span_id,
            trace_id=trace_id,
            parent_span_id=parent_span_id,
            session_id=session_id,
            agent_id=str(agent_id),
            agent_name=str(agent_name),
            framework=fw,  # type: ignore[arg-type]
            operation_type=op,  # type: ignore[arg-type]
            start_time=start,
            end_time=end_time,
            duration_ms=duration_ms,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
            status=status,  # type: ignore[arg-type]
            error_message=err_msg,
            otel_attributes=amap,
        )
    except Exception as exc:
        logger.debug("span_from_stream_dict failed: %s", exc)
        return None


def _maybe_int(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def attach_payloads_from_data_field(span: Span, data_blob: str) -> None:
    """If stream message embeds full PulseTrace JSON in ``data``, merge payloads."""
    try:
        inner = json.loads(data_blob)
    except json.JSONDecodeError:
        return
    if not isinstance(inner, dict):
        return
    span.input_payload = inner.get("input_payload") or span.input_payload
    span.output_payload = inner.get("output_payload") or span.output_payload
