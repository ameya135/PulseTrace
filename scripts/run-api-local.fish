#!/usr/bin/env fish
# Start TimescaleDB (Docker) and run the API on the host with the default dev DB URL (127.0.0.1:5433).
# Usage from repo root: ./scripts/run-api-local.fish
set -l root (dirname (dirname (status -f)))
cd $root
if test -f .venv/bin/activate.fish
    source .venv/bin/activate.fish
end
set -gx PULSETRACE_DB_URL 'postgresql+asyncpg://pulse:pulse@127.0.0.1:5433/pulsetrace'
set -gx PULSETRACE_API_KEY pulsetrace-local-dev
set -gx PULSETRACE_ALLOW_INSECURE_NO_AUTH true
docker compose -f infra/docker-compose.yml up -d timescaledb
set -l max 45
for i in (seq 1 $max)
    if docker compose -f infra/docker-compose.yml exec -T timescaledb pg_isready -U pulse -d pulsetrace >/dev/null 2>&1
        break
    end
    sleep 1
end
bash $root/scripts/apply_db_migrations.sh
exec uvicorn api.main:app --host 127.0.0.1 --port 8000
