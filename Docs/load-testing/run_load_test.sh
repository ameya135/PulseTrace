#!/usr/bin/env bash
# Run load test and record hardware context for Docs/load-testing results.
set -euo pipefail
OUT="${1:-Docs/load-testing/results-$(date +%Y%m%d-%H%M%S).md}"
{
  echo "# Load test $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  uname -a || true
  sysctl -n machdep.cpu.brand_string 2>/dev/null || true
  echo
  python3 "$(dirname "$0")/generator.py" --url "${PULSETRACE_COLLECTOR_URL:-http://127.0.0.1:4318}" --rate "${RATE:-1000}" --duration "${DURATION:-60}"
} | tee "$OUT"
echo "Wrote $OUT"
