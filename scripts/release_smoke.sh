#!/usr/bin/env bash
# Release smoke gate for the local PulseTrace stack.
# This validates API-visible product data using seeded DB rows. It does not
# prove the full OTLP collector -> Redis -> analyzer/eval -> API path.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

COMPOSE=(docker compose -f infra/docker-compose.yml)
API_PORT="${PULSETRACE_RELEASE_SMOKE_API_PORT:-18080}"
API_BASE="http://127.0.0.1:${API_PORT}"
API_KEY="${PULSETRACE_API_KEY:-pulsetrace-local-dev}"
JWT_SECRET="${PULSETRACE_JWT_SECRET:-pulsetrace-release-smoke-secret-32-chars-minimum}"
DB_URL="${PULSETRACE_DB_URL:-postgresql+asyncpg://pulse:pulse@127.0.0.1:5433/pulsetrace}"
REDIS_URL="${PULSETRACE_REDIS_URL:-redis://127.0.0.1:6379/0}"
API_PID=""
PYTHON_BIN=""

log() {
  printf '[release-smoke] %s\n' "$*"
}

fail() {
  printf '[release-smoke] error: %s\n' "$*" >&2
  exit 1
}

cleanup() {
  if [[ -n "$API_PID" ]]; then
    kill "$API_PID" >/dev/null 2>&1 || true
    wait "$API_PID" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || fail "missing required command: $1"
}

curl_json() {
  local path=$1
  shift
  curl -fsS "$@" "${API_BASE}${path}"
}

assert_json_field() {
  local json=$1
  local expr=$2
  JSON_PAYLOAD="$json" "$PYTHON_BIN" - "$expr" <<'PY'
import json
import os
import sys

payload = json.loads(os.environ["JSON_PAYLOAD"])
expr = sys.argv[1]
allowed = {"payload": payload, "len": len, "any": any}
if not eval(expr, {"__builtins__": {}}, allowed):
    raise SystemExit(f"assertion failed: {expr}; payload={payload!r}")
PY
}

require_cmd docker
require_cmd curl
require_cmd uv
if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN=python3
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN=python
else
  fail "missing required command: python3 or python"
fi

log "starting TimescaleDB and Redis"
"${COMPOSE[@]}" up -d timescaledb redis

log "applying migrations"
bash scripts/apply_db_migrations.sh

TRACE_ID="$("$PYTHON_BIN" -c 'import uuid; print(uuid.uuid4())')"
SESSION_ID="$("$PYTHON_BIN" -c 'import uuid; print(uuid.uuid4())')"
WORKSPACE_ID="$("$PYTHON_BIN" -c 'import uuid; print(uuid.uuid4())')"
log "seeding representative trace data trace=${TRACE_ID} session=${SESSION_ID}"
bash scripts/seed_workflow_trace_demo.sh "$TRACE_ID" "$SESSION_ID"

if curl -fsS "${API_BASE}/api/v1/health" >/dev/null 2>&1; then
  log "using existing API at ${API_BASE}"
else
  log "starting temporary API at ${API_BASE}"
  PULSETRACE_DB_URL="$DB_URL" \
  PULSETRACE_REDIS_URL="$REDIS_URL" \
  PULSETRACE_API_KEY="$API_KEY" \
  PULSETRACE_JWT_SECRET="$JWT_SECRET" \
  PULSETRACE_DB_DISABLE_POOL=true \
    uv run --project api uvicorn api.main:app --host 127.0.0.1 --port "$API_PORT" >/tmp/pulsetrace-release-smoke-api.log 2>&1 &
  API_PID=$!

  for _ in {1..40}; do
    if curl -fsS "${API_BASE}/api/v1/health" >/dev/null 2>&1; then
      break
    fi
    sleep 0.5
  done
  curl -fsS "${API_BASE}/api/v1/health" >/dev/null 2>&1 || {
    tail -80 /tmp/pulsetrace-release-smoke-api.log >&2 || true
    fail "temporary API did not become healthy"
  }
fi

TOKEN="$(
  PULSETRACE_JWT_SECRET="$JWT_SECRET" WORKSPACE_ID="$WORKSPACE_ID" uv run --project api python - <<'PY'
import os

from api.auth import create_access_token

print(create_access_token("release-smoke-user", os.environ["WORKSPACE_ID"], "owner"))
PY
)"

log "checking public health/status"
health="$(curl_json /api/v1/health)"
assert_json_field "$health" "payload['status'] == 'ok'"
status="$(curl_json /api/v1/status)"
assert_json_field "$status" "payload['status'] == 'ok'"

auth_header=(-H "X-API-Key: ${API_KEY}")
bearer_header=(-H "Authorization: Bearer ${TOKEN}")

log "checking trace list/detail/spans/graph"
traces="$(curl_json "/api/v1/traces?limit=10" "${auth_header[@]}")"
assert_json_field "$traces" "payload['total'] >= 1"
trace="$(curl_json "/api/v1/traces/${TRACE_ID}" "${auth_header[@]}")"
assert_json_field "$trace" "payload['trace_id'] == '${TRACE_ID}'"
spans="$(curl_json "/api/v1/traces/${TRACE_ID}/spans" "${auth_header[@]}")"
assert_json_field "$spans" "len(payload) >= 1"
graph="$(curl_json "/api/v1/traces/${TRACE_ID}/graph" "${auth_header[@]}")"
assert_json_field "$graph" "payload['trace_id'] == '${TRACE_ID}'"

log "checking evaluation and billing surfaces"
eval_summary="$(curl_json /api/v1/evaluations/summary "${auth_header[@]}")"
assert_json_field "$eval_summary" "'total_evaluations' in payload"
pricing="$(curl_json /api/v1/billing/pricing)"
assert_json_field "$pricing" "any(item['plan'] == 'free' for item in payload)"
usage="$(curl_json /api/v1/billing/usage "${bearer_header[@]}")"
assert_json_field "$usage" "payload['workspace_id'] == '${WORKSPACE_ID}'"

log "passed; smoke used seeded DB data, not full OTLP ingestion"
