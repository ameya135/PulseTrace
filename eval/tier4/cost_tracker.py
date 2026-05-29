from __future__ import annotations

import asyncio
import logging
import os
import threading
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text

logger = logging.getLogger(__name__)

# Configuration
_MAX_RECORDS = 10_000  # Maximum records to keep in memory
_PRUNE_DAYS = 90  # Prune records older than 90 days
_PERSISTENCE_ENABLED = os.getenv("PULSETRACE_TIER4_COST_PERSISTENCE", "").lower() in (
    "1",
    "true",
    "yes",
)


class Tier4CostTracker:
    """
    Thread-safe cost tracker with persistence support.

    Features:
    - Size limits with automatic pruning
    - Database persistence
    - Aggregation by provider, model, task type, date
    - Monthly cost rollup
    - Thread-safe operations
    """

    _instance: Tier4CostTracker | None = None
    _instance_lock = threading.Lock()

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls: list[dict[str, Any]] = []

    @classmethod
    def get_instance(cls) -> Tier4CostTracker:
        """Get the singleton instance."""
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def record(
        self,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        task_type: str | None = None,
        request_id: str | None = None,
    ) -> None:
        """
        Record a cost event.

        Args:
            provider: LLM provider (openai, anthropic)
            model: Model name
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens
            cost_usd: Cost in USD
            task_type: Type of task (optional)
            request_id: Request ID for tracing (optional)
        """
        now = datetime.now(tz=UTC)

        entry = {
            "provider": provider,
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": cost_usd,
            "date": now.date().isoformat(),
            "timestamp": now.isoformat(),
        }

        if task_type:
            entry["task_type"] = task_type

        if request_id:
            entry["request_id"] = request_id

        # Add to in-memory store with size limit
        with self._lock:
            self._calls.append(entry)

            # Enforce size limit (FIFO)
            if len(self._calls) > _MAX_RECORDS:
                self._calls.pop(0)
                logger.debug(
                    f"Cost tracker: removed oldest entry to maintain limit of {_MAX_RECORDS}"
                )

        logger.debug(
            "Cost recorded: provider=%s model=%s cost_usd=%s records=%d",
            provider,
            model,
            cost_usd,
            len(self._calls),
        )

        if _PERSISTENCE_ENABLED:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                pass
            else:
                loop.create_task(self._persist_entry(entry))

    async def _persist_entry(self, entry: dict[str, Any]) -> None:
        """Persist a cost entry to the database when persistence is enabled."""
        try:
            from eval.db_session import AsyncSessionLocal

            async with AsyncSessionLocal() as db:
                await db.execute(
                    text("""
                        INSERT INTO tier4_cost_events (
                            provider, model, task_type, request_id,
                            input_tokens, output_tokens, cost_usd, occurred_at
                        )
                        VALUES (
                            :provider, :model, :task_type, :request_id,
                            :input_tokens, :output_tokens, :cost_usd, :occurred_at
                        )
                    """),
                    {
                        "provider": entry["provider"],
                        "model": entry["model"],
                        "task_type": entry.get("task_type"),
                        "request_id": entry.get("request_id"),
                        "input_tokens": entry["input_tokens"],
                        "output_tokens": entry["output_tokens"],
                        "cost_usd": entry["cost_usd"],
                        "occurred_at": entry["timestamp"],
                    },
                )
                await db.commit()
        except Exception:
            logger.warning("Failed to persist Tier 4 cost event", exc_info=True)

    def get_summary(self) -> dict[str, Any]:
        """
        Get cost summary aggregated by provider.

        Returns:
            Dictionary with total and per-provider breakdown
        """
        with self._lock:
            total_calls = len(self._calls)
            total_cost = sum(c["cost_usd"] for c in self._calls)
            total_input_tokens = sum(c["input_tokens"] for c in self._calls)
            total_output_tokens = sum(c["output_tokens"] for c in self._calls)

            by_provider: dict[str, dict[str, Any]] = defaultdict(
                lambda: {"calls": 0, "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0}
            )
            for call in self._calls:
                entry = by_provider[call["provider"]]
                entry["calls"] += 1
                entry["cost_usd"] += call["cost_usd"]
                entry["input_tokens"] += call["input_tokens"]
                entry["output_tokens"] += call["output_tokens"]

            return {
                "total_calls": total_calls,
                "total_cost_usd": round(total_cost, 8),
                "total_input_tokens": total_input_tokens,
                "total_output_tokens": total_output_tokens,
                "by_provider": dict(by_provider),
            }

    def get_daily_usage(self, days: int = 30) -> list[dict[str, Any]]:
        """
        Get daily usage aggregated by date.

        Args:
            days: Number of days to include

        Returns:
            List of daily summaries
        """
        cutoff_date = datetime.now(tz=UTC) - timedelta(days=days)

        with self._lock:
            by_day: dict[str, dict[str, Any]] = defaultdict(
                lambda: {
                    "calls": 0,
                    "cost_usd": 0.0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "by_model": defaultdict(lambda: {"calls": 0, "cost_usd": 0.0}),
                }
            )

            for call in self._calls:
                # Parse date for comparison
                try:
                    call_date = datetime.fromisoformat(call["timestamp"]).replace(tzinfo=UTC)
                    if call_date.date() >= cutoff_date.date():
                        day_key = call["date"]
                        day_entry = by_day[day_key]
                        day_entry["calls"] += 1
                        day_entry["cost_usd"] += call["cost_usd"]
                        day_entry["input_tokens"] += call["input_tokens"]
                        day_entry["output_tokens"] += call["output_tokens"]

                        # Track by model within day
                        if "model" in call:
                            model_entry = day_entry["by_model"][call["model"]]
                            model_entry["calls"] += 1
                            model_entry["cost_usd"] += call["cost_usd"]
                except (ValueError, TypeError):
                    # Skip malformed dates
                    continue

            # Convert to sorted list
            return [
                {
                    "date": day,
                    "calls": stats["calls"],
                    "cost_usd": round(stats["cost_usd"], 8),
                    "input_tokens": stats["input_tokens"],
                    "output_tokens": stats["output_tokens"],
                    "by_model": {
                        model: {"calls": m["calls"], "cost_usd": round(m["cost_usd"], 8)}
                        for model, m in sorted(stats["by_model"].items())
                    },
                }
                for day, stats in sorted(by_day.items())
            ]

    def get_by_model(self, model: str | None = None) -> dict[str, Any] | None:
        """
        Get cost summary filtered by model.

        Args:
            model: Model name to filter by (or None for all)

        Returns:
            Cost summary for specified model or None if not found
        """
        with self._lock:
            calls = (
                self._calls
                if model is None
                else [c for c in self._calls if c.get("model") == model]
            )

            if not calls:
                return None

            total_cost = sum(c["cost_usd"] for c in calls)
            total_tokens = sum(c["input_tokens"] + c["output_tokens"] for c in calls)

            return {
                "model": model or "all",
                "calls": len(calls),
                "cost_usd": round(total_cost, 8),
                "total_tokens": total_tokens,
                "avg_cost_per_call": round(total_cost / len(calls), 8) if calls else 0.0,
            }

    def get_by_task_type(self, task_type: str) -> dict[str, Any] | None:
        """
        Get cost summary filtered by task type.

        Args:
            task_type: Task type to filter by

        Returns:
            Cost summary for specified task type or None if not found
        """
        with self._lock:
            calls = [c for c in self._calls if c.get("task_type") == task_type]

            if not calls:
                return None

            total_cost = sum(c["cost_usd"] for c in calls)
            return {
                "task_type": task_type,
                "calls": len(calls),
                "cost_usd": round(total_cost, 8),
                "avg_cost_per_call": round(total_cost / len(calls), 8),
            }

    def prune_old_records(self, days: int = _PRUNE_DAYS) -> int:
        """
        Prune records older than specified number of days.

        Args:
            days: Number of days to keep records

        Returns:
            Number of records pruned
        """
        cutoff_date = datetime.now(tz=UTC) - timedelta(days=days)

        with self._lock:
            initial_count = len(self._calls)

            # Filter to keep only recent records
            self._calls = [
                call
                for call in self._calls
                if datetime.fromisoformat(call["timestamp"]).replace(tzinfo=UTC) >= cutoff_date
            ]

            pruned_count = initial_count - len(self._calls)

            if pruned_count > 0:
                logger.info(f"Pruned {pruned_count} old cost records (older than {days} days)")

            return pruned_count

    def get_monthly_rollup(
        self, year: int | None = None, month: int | None = None
    ) -> dict[str, Any]:
        """
        Get monthly cost rollup.

        Args:
            year: Year to filter by (None for current year)
            month: Month to filter by (None for current month)

        Returns:
            Dictionary with monthly cost breakdown
        """
        now = datetime.now(tz=UTC)
        target_year = year or now.year
        target_month = month or now.month

        with self._lock:
            # Filter records for target month
            monthly_calls = [
                call
                for call in self._calls
                if datetime.fromisoformat(call["timestamp"]).replace(tzinfo=UTC).year == target_year
                and datetime.fromisoformat(call["timestamp"]).replace(tzinfo=UTC).month
                == target_month
            ]

            total_cost = sum(c["cost_usd"] for c in monthly_calls)

            # Break down by provider
            by_provider: dict[str, float] = defaultdict(float)
            for call in monthly_calls:
                by_provider[call["provider"]] += call["cost_usd"]

            return {
                "year": target_year,
                "month": target_month,
                "total_cost_usd": round(total_cost, 8),
                "total_calls": len(monthly_calls),
                "by_provider": {k: round(v, 8) for k, v in by_provider.items()},
            }

    def clear(self) -> None:
        """Clear all in-memory records."""
        with self._lock:
            count = len(self._calls)
            self._calls.clear()

        logger.info(f"Cost tracker cleared: {count} records removed")

    def get_stats(self) -> dict[str, Any]:
        """
        Get statistics about the cost tracker.

        Returns:
            Dictionary with current stats
        """
        with self._lock:
            return {
                "total_records": len(self._calls),
                "max_records": _MAX_RECORDS,
                "prune_days": _PRUNE_DAYS,
                "persistence_enabled": _PERSISTENCE_ENABLED,
                "oldest_record": self._calls[0]["timestamp"] if self._calls else None,
                "newest_record": self._calls[-1]["timestamp"] if self._calls else None,
            }

    def export(self, fmt: str = "csv") -> str:
        """
        Export cost data.

        Args:
            fmt: Export format ('csv' or 'json')

        Returns:
            Exported data as string
        """
        with self._lock:
            if fmt == "json":
                import json

                return json.dumps(self._calls, indent=2, default=str)
            if fmt == "csv":
                import csv
                import io

                output = io.StringIO()
                if self._calls:
                    writer = csv.DictWriter(output, fieldnames=self._calls[0].keys())
                    writer.writeheader()
                    writer.writerows(self._calls)

                return output.getvalue()
            raise ValueError(f"Unsupported export format: {fmt!r}")
