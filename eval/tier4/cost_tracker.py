from __future__ import annotations

import threading
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any


class Tier4CostTracker:
    _instance: Tier4CostTracker | None = None
    _instance_lock: threading.Lock = threading.Lock()

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls: list[dict[str, Any]] = []

    @classmethod
    def get_instance(cls) -> Tier4CostTracker:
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
    ) -> None:
        with self._lock:
            self._calls.append(
                {
                    "provider": provider,
                    "model": model,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cost_usd": cost_usd,
                    "date": datetime.now(UTC).date().isoformat(),
                    "timestamp": datetime.now(UTC).isoformat(),
                }
            )

    def get_summary(self) -> dict[str, Any]:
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

    def get_daily_usage(self) -> list[dict[str, Any]]:
        with self._lock:
            by_day: dict[str, dict[str, Any]] = defaultdict(
                lambda: {"calls": 0, "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0}
            )
            for call in self._calls:
                day_key = call["date"]
                entry = by_day[day_key]
                entry["calls"] += 1
                entry["cost_usd"] += call["cost_usd"]
                entry["input_tokens"] += call["input_tokens"]
                entry["output_tokens"] += call["output_tokens"]
            return [{"date": day, **stats} for day, stats in sorted(by_day.items())]
