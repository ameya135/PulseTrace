# Python Placeholder Collector — Throughput Baseline

## Target

~1,000 spans/sec sustained throughput (sufficient for Months 1–3 development use).

No P99 SLO beyond "does not block the agent call." Batching window: 100ms default.

## Design Limits

| Metric | Value |
|---|---|
| Protocol | HTTP/JSON (:4318) + gRPC (:4317) |
| Batch window | 100ms |
| Max batch size | 500 spans |
| Redis stream | `pt:stream:spans` (maxlen 100K, approximate) |
| Python runtime | CPython 3.11, asyncio |

## Comparison Baseline

This document will be updated with Go collector (Task 1.6) P99 measurements for direct comparison.
Expected Go improvement: 10x (10,000 spans/sec, P99 < 5ms on 2-core hardware).
