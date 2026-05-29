#!/usr/bin/env bash
# Full OTLP ingestion release gate.
# Validates: OTLP HTTP -> collector -> Redis -> analyzer -> TimescaleDB -> API.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

COMPOSE=(docker compose -f infra/docker-compose.yml)
COLLECTOR_BASE="${PULSETRACE_E2E_COLLECTOR_BASE:-http://127.0.0.1:4318}"
API_BASE="${PULSETRACE_E2E_API_BASE:-http://127.0.0.1:8000}"
API_KEY="${PULSETRACE_API_KEY:-pulsetrace-local-dev}"
SERVICE_TIMEOUT="${PULSETRACE_E2E_SERVICE_TIMEOUT:-60}"
REDIS_TIMEOUT="${PULSETRACE_E2E_REDIS_TIMEOUT:-30}"
DB_API_TIMEOUT="${PULSETRACE_E2E_DB_API_TIMEOUT:-90}"
EVAL_TIMEOUT="${PULSETRACE_E2E_EVAL_TIMEOUT:-60}"
BUILD_SERVICES="${PULSETRACE_E2E_BUILD:-1}"
TMP_DIR="${TMPDIR:-/tmp}"
PAYLOAD_FILE=""
IDS_FILE=""

log() {
  printf '[release-e2e-otlp] %s\n' "$*"
}

warn() {
  printf '[release-e2e-otlp] warning: %s\n' "$*" >&2
}

fail() {
  printf '[release-e2e-otlp] error: %s\n' "$*" >&2
  print_diagnostics || true
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || fail "missing required command: $1"
}

python_bin() {
  if command -v python3 >/dev/null 2>&1; then
    printf 'python3'
  elif command -v python >/dev/null 2>&1; then
    printf 'python'
  else
    fail "missing required command: python3 or python"
  fi
}

print_diagnostics() {
  log "diagnostics: compose service status"
  "${COMPOSE[@]}" ps || true
  log "diagnostics: recent collector logs"
  "${COMPOSE[@]}" logs --tail=80 collector || true
  log "diagnostics: recent analyzer logs"
  "${COMPOSE[@]}" logs --tail=80 analyzer || true
  log "diagnostics: recent eval-engine logs"
  "${COMPOSE[@]}" logs --tail=80 eval-engine || true
  log "diagnostics: recent api logs"
  "${COMPOSE[@]}" logs --tail=80 api || true
  if [[ -n "${TRACE_ID:-}" || -n "${SESSION_ID:-}" ]]; then
    log "diagnostics: trace_id=${TRACE_ID:-unknown} session_id=${SESSION_ID:-unknown}"
  fi
}

cleanup() {
  [[ -n "$PAYLOAD_FILE" ]] && rm -f "$PAYLOAD_FILE"
  [[ -n "$IDS_FILE" ]] && rm -f "$IDS_FILE"
}
trap cleanup EXIT

poll_until() {
  local timeout=$1
  local description=$2
  shift 2
  local deadline=$((SECONDS + timeout))
  local last_output=""
  while (( SECONDS < deadline )); do
    if last_output="$("$@" 2>&1)"; then
      log "passed: ${description}"
      return 0
    fi
    sleep 2
  done
  printf '%s\n' "$last_output" >&2
  fail "timed out waiting for ${description}"
}

poll_until_soft() {
  local timeout=$1
  local description=$2
  shift 2
  local deadline=$((SECONDS + timeout))
  local last_output=""
  while (( SECONDS < deadline )); do
    if last_output="$("$@" 2>&1)"; then
      log "passed: ${description}"
      return 0
    fi
    sleep 2
  done
  [[ -n "$last_output" ]] && printf '%s\n' "$last_output" >&2
  warn "timed out waiting for ${description}"
  return 1
}

json_assert() {
  local expr=$1
  local payload=$2
  JSON_PAYLOAD="$payload" "$PYTHON_BIN" - "$expr" <<'PY'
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

curl_json() {
  local path=$1
  shift
  curl -fsS "$@" "${API_BASE}${path}"
}

collector_health_ok() {
  local body
  body="$(curl -fsS "${COLLECTOR_BASE}/health")"
  json_assert "payload['status'] == 'ok'" "$body"
}

api_health_ok() {
  local body
  body="$(curl_json /api/v1/health)"
  json_assert "payload['status'] == 'ok'" "$body"
}

redis_contains_trace() {
  local entries
  entries="$("${COMPOSE[@]}" exec -T redis redis-cli XREVRANGE pt:stream:spans + - COUNT 200)"
  grep -q "$TRACE_HEX" <<<"$entries"
}

psql_scalar() {
  local sql=$1
  "${COMPOSE[@]}" exec -T timescaledb psql -U pulse -d pulsetrace -tAc "$sql" |
    tr -d '[:space:]'
}

db_spans_ready() {
  local count
  count="$(psql_scalar "SELECT COUNT(*) FROM spans WHERE trace_id = '${TRACE_ID}'::uuid")"
  [[ "$count" =~ ^[0-9]+$ ]] && (( count >= 2 ))
}

db_workflow_ready() {
  local count
  count="$(psql_scalar "SELECT COUNT(*) FROM workflow_traces WHERE trace_id = '${TRACE_ID}'::uuid")"
  [[ "$count" =~ ^[0-9]+$ ]] && (( count >= 1 ))
}

db_graph_ready() {
  local count
  count="$(psql_scalar "SELECT COUNT(*) FROM agent_graphs WHERE trace_id = '${TRACE_ID}'::uuid")"
  [[ "$count" =~ ^[0-9]+$ ]] && (( count >= 1 ))
}

api_trace_ready() {
  curl_json "/api/v1/traces/${TRACE_ID}" -H "X-API-Key: ${API_KEY}" >/dev/null
}

api_spans_ready() {
  local body
  body="$(curl_json "/api/v1/traces/${TRACE_ID}/spans" -H "X-API-Key: ${API_KEY}")"
  json_assert "len(payload) >= 2" "$body"
}

api_graph_ready() {
  local body
  body="$(curl_json "/api/v1/traces/${TRACE_ID}/graph" -H "X-API-Key: ${API_KEY}")"
  json_assert "len(payload['nodes']) >= 2" "$body"
}

api_eval_ready() {
  local body
  body="$(curl_json "/api/v1/traces/${TRACE_ID}/evaluations" -H "X-API-Key: ${API_KEY}")"
  json_assert "len(payload) >= 1" "$body"
}

emit_payload() {
  PAYLOAD_FILE="$(mktemp "${TMP_DIR%/}/pulsetrace-otlp-payload.XXXXXX.json")"
  IDS_FILE="$(mktemp "${TMP_DIR%/}/pulsetrace-otlp-ids.XXXXXX.env")"
  "$PYTHON_BIN" - "$PAYLOAD_FILE" "$IDS_FILE" <<'PY'
import json
import sys
import time
import uuid

payload_path = sys.argv[1]
ids_path = sys.argv[2]

trace_uuid = uuid.uuid4()
session_uuid = uuid.uuid4()
trace_hex = trace_uuid.hex
planner_span = uuid.uuid4().hex[:16]
worker_span = uuid.uuid4().hex[:16]
start = int(time.time() * 1_000_000_000)

def attr(key: str, value: object) -> dict[str, object]:
    return {"key": key, "value": {"stringValue": str(value)}}

def span(span_id: str, name: str, agent_id: str, agent_name: str, operation: str, offset_ms: int) -> dict[str, object]:
    return {
        "traceId": trace_hex,
        "spanId": span_id,
        "parentSpanId": "",
        "name": f"{agent_name}.{operation}",
        "startTimeUnixNano": start + offset_ms * 1_000_000,
        "endTimeUnixNano": start + (offset_ms + 25) * 1_000_000,
        "status": {"code": 1},
        "attributes": [
            attr("pt.session.id", session_uuid),
            attr("pt.agent.id", agent_id),
            attr("pt.agent.name", agent_name),
            attr("pt.agent.framework", "custom"),
            attr("pt.operation.type", operation),
            attr("gen_ai.request.model", "synthetic-e2e"),
            attr("gen_ai.usage.input_tokens", 12),
            attr("gen_ai.usage.output_tokens", 8),
            attr("pt.cost.usd", "0.000001"),
        ],
    }

payload = {
    "resourceSpans": [
        {
            "scopeSpans": [
                {
                    "spans": [
                        span(planner_span, "planner.llm_call", "planner", "planner", "llm_call", 0),
                        span(worker_span, "worker.tool_call", "worker", "worker", "tool_call", 40),
                    ]
                }
            ]
        }
    ]
}

with open(payload_path, "w", encoding="utf-8") as f:
    json.dump(payload, f)

with open(ids_path, "w", encoding="utf-8") as f:
    f.write(f"TRACE_ID={trace_uuid}\n")
    f.write(f"TRACE_HEX={trace_hex}\n")
    f.write(f"SESSION_ID={session_uuid}\n")
    f.write(f"PLANNER_SPAN_ID={planner_span}\n")
    f.write(f"WORKER_SPAN_ID={worker_span}\n")
PY
  # shellcheck disable=SC1090
  source "$IDS_FILE"
}

post_otlp_payload() {
  local body
  body="$(
    curl -fsS \
      -H "Content-Type: application/json" \
      --data-binary "@${PAYLOAD_FILE}" \
      "${COLLECTOR_BASE}/v1/traces"
  )"
  if [[ -n "${body//[[:space:]]/}" ]]; then
    json_assert "payload['accepted'] >= 2" "$body"
  else
    warn "collector returned an empty 2xx response; downstream Redis, DB, and API checks will verify acceptance"
  fi
}

require_cmd docker
require_cmd curl
require_cmd grep
require_cmd mktemp
PYTHON_BIN="$(python_bin)"

log "starting full ingestion stack"
if [[ "$BUILD_SERVICES" == "1" ]]; then
  log "building required ingestion services"
  "${COMPOSE[@]}" build collector analyzer api
else
  warn "skipping required service rebuild because PULSETRACE_E2E_BUILD=${BUILD_SERVICES}"
fi

log "starting required ingestion services"
"${COMPOSE[@]}" --profile full up -d --no-build timescaledb redis collector analyzer api

if "${COMPOSE[@]}" images -q eval-engine | grep -q .; then
  log "starting existing eval-engine image for best-effort eval visibility"
  if ! "${COMPOSE[@]}" --profile full up -d --no-build eval-engine; then
    warn "eval-engine did not start; continuing because eval visibility is best-effort in this gate"
  fi
else
  warn "eval-engine image is not available locally; skipping best-effort eval service startup"
fi

log "applying migrations"
bash scripts/apply_db_migrations.sh

log "waiting for collector and API health"
poll_until "$SERVICE_TIMEOUT" "collector health" collector_health_ok
poll_until "$SERVICE_TIMEOUT" "api health" api_health_ok

emit_payload
log "emitting OTLP trace trace_id=${TRACE_ID} trace_hex=${TRACE_HEX} session_id=${SESSION_ID}"
post_otlp_payload
log "passed: collector accepted OTLP payload"

poll_until "$REDIS_TIMEOUT" "Redis pt:stream:spans contains trace" redis_contains_trace
poll_until "$DB_API_TIMEOUT" "TimescaleDB spans rows" db_spans_ready
poll_until "$DB_API_TIMEOUT" "TimescaleDB workflow_traces row" db_workflow_ready
poll_until "$DB_API_TIMEOUT" "TimescaleDB agent_graphs row" db_graph_ready
poll_until "$DB_API_TIMEOUT" "API trace detail" api_trace_ready
poll_until "$DB_API_TIMEOUT" "API trace spans" api_spans_ready
poll_until "$DB_API_TIMEOUT" "API trace graph" api_graph_ready

if poll_until_soft "$EVAL_TIMEOUT" "API trace evaluations" api_eval_ready; then
  log "passed: eval output visible"
else
  warn "eval output did not appear before timeout; continuing because eval visibility is best-effort in this gate"
fi

log "passed: OTLP ingestion E2E trace_id=${TRACE_ID} session_id=${SESSION_ID}"
