"""Persist evaluation-driven alerts to ``operational_alerts`` and optional Redis stream."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from pulsetrace_core.models import EvaluationResult, Span
from sqlalchemy import text

from eval.db_session import AsyncSessionLocal

logger = logging.getLogger(__name__)


async def persist_evaluation_result(er: EvaluationResult) -> None:
    """Store an evaluation result in the durable analytics table."""
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("""
                    INSERT INTO evaluation_results (
                        result_id, span_id, trace_id, evaluation_type, tier_used,
                        score, confidence, verdict, details, model_used, latency_ms,
                        "timestamp", llm_call_made
                    ) VALUES (
                        :result_id, :span_id, :trace_id, :evaluation_type, :tier_used,
                        :score, :confidence, :verdict, CAST(:details AS jsonb),
                        :model_used, :latency_ms, :timestamp, :llm_call_made
                    )
                    ON CONFLICT (result_id, "timestamp") DO NOTHING
                """),
                {
                    "result_id": er.result_id,
                    "span_id": er.span_id,
                    "trace_id": er.trace_id,
                    "evaluation_type": er.evaluation_type,
                    "tier_used": er.tier_used,
                    "score": er.score,
                    "confidence": er.confidence,
                    "verdict": er.verdict,
                    "details": json.dumps(er.details),
                    "model_used": er.model_used,
                    "latency_ms": er.latency_ms,
                    "timestamp": er.timestamp,
                    "llm_call_made": er.llm_call_made,
                },
            )
            await session.commit()
    except Exception:
        logger.warning("evaluation_results insert failed", exc_info=True)


async def persist_evaluation_alert(
    redis: Any,
    span: Span,
    er: EvaluationResult,
    *,
    use_db: bool = True,
) -> None:
    """Record warn/fail evaluation results as operational alerts."""
    if er.verdict not in ("warn", "fail"):
        return
    aid = uuid4()
    ts = datetime.now(tz=UTC)
    sid = span.session_id
    tid = span.trace_id
    msg = f"{er.evaluation_type}: {er.verdict} (score={er.score:.3f})"
    payload = {
        "evaluation_type": er.evaluation_type,
        "verdict": er.verdict,
        "score": er.score,
        "tier_used": er.tier_used,
        "span_id": str(er.span_id),
        "result_id": str(er.result_id),
    }
    sev = "critical" if er.verdict == "fail" else "warning"

    if use_db:
        try:
            async with AsyncSessionLocal() as session:
                await session.execute(
                    text("""
                        INSERT INTO operational_alerts (
                            alert_id, session_id, trace_id, alert_type, severity, message,
                            source, payload, llm_free, resolved, "timestamp"
                        ) VALUES (
                            :alert_id, :session_id, :trace_id, :alert_type, :severity, :message,
                            :source, CAST(:payload AS jsonb), TRUE, FALSE, :ts
                        )
                    """),
                    {
                        "alert_id": aid,
                        "session_id": sid,
                        "trace_id": tid,
                        "alert_type": er.evaluation_type,
                        "severity": sev,
                        "message": msg,
                        "source": "eval",
                        "payload": json.dumps(payload),
                        "ts": ts,
                    },
                )
                await session.commit()
        except Exception:
            logger.warning("operational_alerts insert failed for eval result", exc_info=True)

    alert_body = {
        "alert_id": str(aid),
        "session_id": str(sid) if sid else "",
        "trace_id": str(tid),
        "alert_type": er.evaluation_type,
        "severity": sev,
        "message": msg,
        "timestamp": ts.isoformat(),
        "resolved": False,
        "llm_free": True,
    }
    if redis is not None:
        try:
            await redis.xadd(
                "pt:stream:alerts",
                {"data": json.dumps(alert_body)},
                maxlen=100_000,
                approximate=True,
            )
        except Exception:
            logger.debug("Redis xadd eval alert failed", exc_info=True)


def _parse_uuid(val: str | None) -> UUID | None:
    if not val:
        return None
    try:
        return UUID(str(val).strip())
    except ValueError:
        return None


async def persist_circuit_breaker_operational_alert(alert: dict[str, Any]) -> None:
    """Store circuit-breaker dispatch payload in ``operational_alerts``."""
    aid = _parse_uuid(str(alert.get("event_id", ""))) or uuid4()
    sid = _parse_uuid(str(alert.get("session_id", "")))
    tid = _parse_uuid(str(alert.get("trace_id", "")))
    alert_type = str(alert.get("alert_type", "circuit_breaker"))
    sev = str(alert.get("severity", "warning"))
    msg = str(
        alert.get("message")
        or f"Circuit breaker: {alert.get('action_taken', alert.get('action', 'alert'))}"
    )
    ts_raw = alert.get("timestamp")
    if isinstance(ts_raw, str):
        try:
            ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
        except ValueError:
            ts = datetime.now(tz=UTC)
    else:
        ts = datetime.now(tz=UTC)
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("""
                    INSERT INTO operational_alerts (
                        alert_id, session_id, trace_id, alert_type, severity, message,
                        source, payload, llm_free, resolved, "timestamp"
                    ) VALUES (
                        :alert_id, :session_id, :trace_id, :alert_type, :severity, :message,
                        :source, CAST(:payload AS jsonb), TRUE, FALSE, :ts
                    )
                """),
                {
                    "alert_id": aid,
                    "session_id": sid,
                    "trace_id": tid,
                    "alert_type": alert_type,
                    "severity": sev,
                    "message": msg,
                    "source": "circuit_breaker",
                    "payload": json.dumps(alert),
                    "ts": ts,
                },
            )
            await session.commit()
    except Exception:
        logger.warning("operational_alerts insert failed for circuit breaker", exc_info=True)
