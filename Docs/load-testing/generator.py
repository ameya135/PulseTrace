#!/usr/bin/env python3
"""Synthetic OTLP JSON load generator for the collector HTTP endpoint.

Example::

    python generator.py --url http://localhost:4318 --rate 1000 --duration 60 --framework langgraph
"""

from __future__ import annotations

import argparse
import asyncio
import time
import uuid

import httpx


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    return sorted_vals[f] + (k - f) * (sorted_vals[c] - sorted_vals[f])


async def generate_load(
    target_url: str,
    spans_per_sec: int,
    duration_secs: int,
    framework: str = "langgraph",
) -> dict[str, float | int]:
    """Fire spans at target_url at specified rate. Returns P50/P99 latencies."""
    latencies: list[float] = []
    interval = 1.0 / max(spans_per_sec, 1)
    deadline = time.monotonic() + duration_secs

    async with httpx.AsyncClient(timeout=30.0) as client:
        while time.monotonic() < deadline:
            t0 = time.perf_counter()
            tid = uuid.uuid4().hex
            sid = uuid.uuid4().hex[:16]
            body = {
                "resourceSpans": [
                    {
                        "scopeSpans": [
                            {
                                "spans": [
                                    {
                                        "traceId": tid,
                                        "spanId": sid,
                                        "name": "agent.llm_call",
                                        "startTimeUnixNano": int(time.time() * 1e9),
                                        "attributes": [
                                            {
                                                "key": "pt.agent.id",
                                                "value": {"stringValue": "load-gen"},
                                            },
                                            {
                                                "key": "pt.agent.framework",
                                                "value": {"stringValue": framework},
                                            },
                                        ],
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
            await client.post(f"{target_url.rstrip('/')}/v1/traces", json=body)
            latencies.append((time.perf_counter() - t0) * 1000)
            await asyncio.sleep(max(0, interval - latencies[-1] / 1000))

    if not latencies:
        return {"p50_ms": 0.0, "p99_ms": 0.0, "total_spans": 0}
    s = sorted(latencies)
    return {
        "p50_ms": _percentile(s, 50),
        "p99_ms": _percentile(s, 99),
        "total_spans": len(latencies),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="PulseTrace collector load generator")
    p.add_argument("--url", default="http://127.0.0.1:4318", help="Collector HTTP base URL")
    p.add_argument("--rate", type=int, default=100, help="Spans per second")
    p.add_argument("--duration", type=int, default=30, help="Duration in seconds")
    p.add_argument("--framework", default="langgraph")
    args = p.parse_args()
    out = asyncio.run(generate_load(args.url, args.rate, args.duration, args.framework))
    print(out)


if __name__ == "__main__":
    main()
