#!/usr/bin/env bash
# Apply infra/db/migrations/*.sql in numeric order to the TimescaleDB used by compose.
# Handles partial DB state: if only `spans` exists (001 failed mid-file), applies
# scripts/sql/repair_001_after_spans.sql instead of re-running 001_initial.sql.
# Requires: `docker compose -f infra/docker-compose.yml` timescaledb running.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
COMPOSE=(docker compose -f infra/docker-compose.yml)
PSQL=( "${COMPOSE[@]}" exec -T timescaledb psql -U pulse -d pulsetrace )

if ! "${COMPOSE[@]}" exec -T timescaledb pg_isready -U pulse -d pulsetrace >/dev/null 2>&1; then
  echo "error: timescaledb is not accepting connections (start it: docker compose -f infra/docker-compose.yml up -d timescaledb)" >&2
  exit 1
fi

regclass_exists() {
  local rel=$1
  "${PSQL[@]}" -tAc "SELECT COALESCE(to_regclass('${rel}')::text, '')" | tr -d '[:space:]'
}

have_wt=$(regclass_exists 'public.workflow_traces')
have_spans=$(regclass_exists 'public.spans')

if [[ -n "$have_wt" ]]; then
  echo "001 present (workflow_traces exists); skipping 001 / repair."
elif [[ -n "$have_spans" ]]; then
  echo "Partial schema: spans exists without full 001; applying scripts/sql/repair_001_after_spans.sql ..."
  "${PSQL[@]}" -v ON_ERROR_STOP=1 <"$ROOT/scripts/sql/repair_001_after_spans.sql"
else
  echo "Applying infra/db/migrations/001_initial.sql ..."
  "${PSQL[@]}" -v ON_ERROR_STOP=1 <"$ROOT/infra/db/migrations/001_initial.sql"
fi

shopt -s nullglob
all=(infra/db/migrations/[0-9][0-9][0-9]_*.sql)
if ((${#all[@]} == 0)); then
  echo "error: no migration files under infra/db/migrations/" >&2
  exit 1
fi
IFS=$'\n' sorted=($(printf '%s\n' "${all[@]}" | sort))
for f in "${sorted[@]}"; do
  [[ $(basename "$f") == 001_initial.sql ]] && continue
  echo "Applying $(basename "$f")..."
  "${PSQL[@]}" -v ON_ERROR_STOP=1 <"$f"
done
echo "Migrations applied."
