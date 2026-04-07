# Load test results — local stub collector

| Field | Value |
|-------|--------|
| Date (UTC) | 2026-04-07 |
| Environment | macOS 15.6 (Darwin 24.6.0), arm64 (Apple Silicon); local dev machine |
| Collector | **Stub** — `Docs/load-testing/record_local_baseline.py` starts `HTTPServer` on `127.0.0.1:19876` accepting `POST /v1/traces` (reads request body, returns HTTP 200, empty body). Not the Go/Rust collector or Docker stack. |
| Rate (spans/sec) | 50 |
| Duration | 3 s |
| P50 ms | 1.83 |
| P99 ms | 3.77 |
| Total spans | 140 |
| Notes | Validates `generator.py` + httpx path end-to-end. For production-style numbers, run `generator.py` against a real collector (`docker compose` profile) on Linux/bare metal and fill `results-template.md`. |

## Method

```bash
cd api && uv run python ../Docs/load-testing/record_local_baseline.py
```

Output (JSON):

```json
{
  "p50_ms": 1.8340210081078112,
  "p99_ms": 3.7668113945983306,
  "total_spans": 140
}
```

## Reproducibility

- Requires `httpx` (satisfied by `api` project `uv` environment).
- The stub handler must consume the full POST body and send `Content-Length: 0` so HTTP/1.1 keep-alive clients (httpx) do not fail with `ReadError`.
