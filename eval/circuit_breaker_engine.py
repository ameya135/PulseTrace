from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import text

logger = logging.getLogger(__name__)


class AlertDispatcher:
    def __init__(self) -> None:
        self._slack_webhook_url = os.getenv("PULSETRACE_SLACK_WEBHOOK_URL", "")
        self._generic_webhook_url = os.getenv("PULSETRACE_GENERIC_WEBHOOK_URL", "")

    async def dispatch(self, alert: dict[str, Any], channels: list[str]) -> None:
        tasks = []
        for channel in channels:
            if channel == "slack" and self._slack_webhook_url:
                tasks.append(self._post_slack(alert))
            elif channel == "webhook" and self._generic_webhook_url:
                tasks.append(self._post_webhook(alert))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _post_slack(self, alert: dict[str, Any]) -> None:
        try:
            import urllib.request

            alert_type = alert.get("alert_type", "unknown")
            action_taken = alert.get("action_taken", "alert")
            text_msg = f"PulseTrace Alert: {alert_type} — {action_taken}"
            alert_for_block = alert.get("alert_type", "Alert")
            severity = alert.get("severity", "warn")
            trace_id = alert.get("trace_id", "N/A")
            action_block = alert.get("action_taken", "none")
            data = json.dumps(
                {
                    "text": text_msg,
                    "blocks": [
                        {
                            "type": "section",
                            "text": {
                                "type": "mrkdwn",
                                "text": (
                                    f"*{alert_for_block}* — {severity}\n"
                                    f"Trace: `{trace_id}`\n"
                                    f"Action: `{action_block}`"
                                ),
                            },
                        }
                    ],
                }
            ).encode()
            req = urllib.request.Request(  # noqa: S310
                self._slack_webhook_url,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=5)  # noqa: S310
        except Exception as e:
            logger.warning("Slack webhook dispatch failed: %s", e)

    async def _post_webhook(self, alert: dict[str, Any]) -> None:
        try:
            import urllib.request

            data = json.dumps(alert).encode()
            req = urllib.request.Request(  # noqa: S310
                self._generic_webhook_url,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=5)  # noqa: S310
        except Exception as e:
            logger.warning("Generic webhook dispatch failed: %s", e)


class CircuitBreakerEngine:
    def __init__(
        self,
        redis_client: Any = None,  # noqa: ANN401
        db_session_factory: Any = None,  # noqa: ANN401
    ) -> None:
        self._redis = redis_client
        self._db_session_factory = db_session_factory
        self._dispatcher = AlertDispatcher()
        self._quality_state: dict[str, list[float]] = defaultdict(list)
        self._rules_cache: list[dict[str, Any]] | None = None
        self._rules_cache_ts: float = 0.0

    async def _get_rules(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        if self._rules_cache is not None and (now - self._rules_cache_ts) < 30.0:
            return self._rules_cache
        rules = await self._load_rules_from_db()
        self._rules_cache = rules
        self._rules_cache_ts = now
        return rules

    async def _load_rules_from_db(self) -> list[dict[str, Any]]:
        if self._db_session_factory is None:
            return []
        async with self._db_session_factory() as session:
            r = await session.execute(
                text("SELECT * FROM circuit_breaker_rules WHERE enabled = true")
            )
            return [dict(row._mapping) for row in r]

    async def evaluate_alert(self, alert: dict[str, Any]) -> list[dict[str, Any]]:
        rules = await self._get_rules()
        triggered: list[dict[str, Any]] = []
        alert_type = alert.get("alert_type", "")

        for rule in rules:
            trigger_type = rule.get("trigger_type", "")
            if trigger_type != alert_type and not (
                alert_type
                in ("loop_detected", "loop_topological", "loop_convergence", "loop_semantic_stall")
                and trigger_type == "loop"
            ):
                continue

            condition = rule.get("condition", {})
            if isinstance(condition, str):
                condition = json.loads(condition)

            if self._matches_condition(alert, trigger_type, condition):
                event = await self._fire_rule(rule, alert)
                if event is not None:
                    triggered.append(event)

        return triggered

    async def evaluate_eval_result(self, eval_result: dict[str, Any]) -> list[dict[str, Any]]:
        rules = await self._get_rules()
        triggered: list[dict[str, Any]] = []
        verdict = eval_result.get("verdict", "")
        score = eval_result.get("score", 0.0)
        agent_id = eval_result.get("agent_id", "unknown")
        trace_id = eval_result.get("trace_id", "")

        quality_rules = [r for r in rules if r.get("trigger_type") == "quality_threshold"]

        for rule in quality_rules:
            condition = rule.get("condition", {})
            if isinstance(condition, str):
                condition = json.loads(condition)

            threshold = condition.get("threshold", 0.6)
            consecutive = condition.get("consecutive", 3)
            metric = condition.get("metric", "score")

            rule_key = f"{rule.get('rule_id')}:{trace_id}"
            state = self._quality_state[rule_key]

            value = score if metric == "score" else (1.0 if verdict == "pass" else 0.0)
            state.append(value)

            if len(state) > consecutive:
                state.pop(0)

            if len(state) >= consecutive and all(v < threshold for v in state):
                alert = {
                    "alert_type": "quality_threshold",
                    "severity": "critical",
                    "trace_id": trace_id,
                    "session_id": eval_result.get("session_id") or eval_result.get("trace_id", ""),
                    "agent_id": agent_id,
                    "evaluation_type": eval_result.get("evaluation_type", ""),
                    "score": score,
                    "verdict": verdict,
                    "timestamp": datetime.now(tz=UTC).isoformat(),
                }
                event = await self._fire_rule(rule, alert)
                if event is not None:
                    triggered.append(event)

        return triggered

    async def evaluate_risk_score(
        self,
        *,
        agent_id: str,
        risk_score: float,
        trace_id: str = "",
        session_id: str = "",
    ) -> list[dict[str, Any]]:
        """Evaluate circuit breaker rules when an AISPM risk score is computed."""
        alert: dict[str, Any] = {
            "alert_type": "risk_score_threshold",
            "severity": "critical",
            "trace_id": trace_id,
            "session_id": session_id,
            "agent_id": agent_id,
            "details": {"risk_score": risk_score},
            "timestamp": datetime.now(tz=UTC).isoformat(),
        }
        return await self.evaluate_alert(alert)

    def _matches_condition(
        self, alert: dict[str, Any], trigger_type: str, condition: dict[str, Any]
    ) -> bool:
        if trigger_type == "loop":
            return True
        if trigger_type == "cost_overrun":
            threshold = float(condition.get("threshold_usd", 1.0))
            current_cost = float(alert.get("details", {}).get("current_cost_usd", 0))
            return bool(current_cost > threshold)
        if trigger_type == "stall":
            timeout_s = float(condition.get("timeout_seconds", 300))
            duration = float(alert.get("details", {}).get("duration_seconds", 0))
            return bool(duration > timeout_s)
        if trigger_type == "error_rate":
            threshold = float(condition.get("threshold", 0.5))
            error_count = int(alert.get("details", {}).get("error_count", 0))
            total_count = int(alert.get("details", {}).get("total_count", 1))
            return bool((total_count > 0) and (error_count / total_count > threshold))
        if trigger_type == "risk_score_threshold":
            threshold = float(condition.get("max_risk_score", 700))
            rs = float(alert.get("details", {}).get("risk_score", alert.get("risk_score", 0)))
            return bool(rs >= threshold)
        return False

    async def _fire_rule(
        self, rule: dict[str, Any], alert: dict[str, Any]
    ) -> dict[str, Any] | None:
        action = rule.get("action", "pause_and_alert")
        rule_id = rule.get("rule_id", "")
        alert_channels = rule.get("alert_channels", [])
        if isinstance(alert_channels, str):
            alert_channels = json.loads(alert_channels)

        event_id = uuid4()
        triggered_at = datetime.now(tz=UTC)
        trace_id = alert.get("trace_id", "")
        session_id = alert.get("session_id", "")

        event = {
            "event_id": str(event_id),
            "rule_id": str(rule_id),
            "trace_id": trace_id,
            "session_id": session_id,
            "triggered_at": triggered_at.isoformat(),
            "action_taken": action,
            "trigger_details": json.dumps(alert),
        }

        await self._write_event_to_db(event)

        dispatch_alert = {
            **alert,
            "action_taken": action,
            "rule_id": str(rule_id),
            "event_id": str(event_id),
        }

        if action == "reroute":
            dispatch_alert["reroute_graph_id"] = rule.get("reroute_graph_id")

        if self._redis is not None:
            try:
                await self._redis.xadd(
                    "pt:stream:alerts",
                    {"data": json.dumps(dispatch_alert)},
                    maxlen=100_000,
                    approximate=True,
                )
            except Exception as e:
                logger.warning("Failed to publish circuit breaker event to Redis: %s", e)

        try:
            from eval.alert_utils import persist_circuit_breaker_operational_alert

            await persist_circuit_breaker_operational_alert(dispatch_alert)
        except Exception:
            logger.debug("operational_alerts persist for circuit breaker failed", exc_info=True)

        if alert_channels:
            await self._dispatcher.dispatch(dispatch_alert, alert_channels)

        return event

    async def _write_event_to_db(self, event: dict[str, Any]) -> None:
        if self._db_session_factory is None:
            return
        try:
            async with self._db_session_factory() as session:
                await session.execute(
                    text(
                        "INSERT INTO circuit_breaker_events"
                        "  (event_id, rule_id, trace_id, session_id,"
                        "   triggered_at, action_taken, trigger_details)"
                        " VALUES"
                        "  (:event_id, :rule_id, :trace_id, :session_id,"
                        "   :triggered_at, :action_taken, :trigger_details)"
                    ),
                    event,
                )
                await session.commit()
        except Exception as e:
            logger.warning("Failed to write circuit breaker event to DB: %s", e)
