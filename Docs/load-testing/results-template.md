# Load test results

| Field | Value |
|-------|--------|
| Date (UTC) | YYYY-MM-DD |
| Hardware | CPU / RAM / disk class |
| Collector | Go default or Rust (`--profile rust`) |
| Rate (spans/sec) | |
| Duration | |
| P50 ms | |
| P99 ms | |
| Total spans | |
| Notes | e.g. Docker Desktop, Linux bare metal |

## Method

- `Docs/load-testing/generator.py` against collector HTTP `:4318`.
- Record `docker compose` profile and `PULSETRACE_*` env relevant to batching.
