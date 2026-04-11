#!/usr/bin/env bash
# Insert one workflow_traces row (+ graph + span) so the dashboard can list sessions.
# Usage: ./scripts/seed_workflow_trace_demo.sh <trace_uuid> <session_uuid>
# Requires: docker compose timescaledb up, same DB URL as API.
set -euo pipefail
TRACE_ID="${1:?trace_id}"
SESSION_ID="${2:?session_id}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
docker compose -f infra/docker-compose.yml exec -T timescaledb psql -U pulse -d pulsetrace -v ON_ERROR_STOP=1 <<SQL
DELETE FROM spans WHERE trace_id = '$TRACE_ID'::uuid;
DELETE FROM agent_graphs WHERE trace_id = '$TRACE_ID'::uuid;
DELETE FROM workflow_traces WHERE trace_id = '$TRACE_ID'::uuid;

INSERT INTO workflow_traces (
  trace_id, session_id, workflow_name, start_time, end_time, duration_ms,
  total_cost_usd, total_input_tokens, total_output_tokens, agent_count, span_count, status
) VALUES (
  '$TRACE_ID'::uuid,
  '$SESSION_ID'::uuid,
  'HierarchicalContentTeam',
  NOW() - interval '2 minutes',
  NOW(),
  120000,
  0, 0, 0, 3, 5,
  'completed'
);

INSERT INTO agent_graphs (
  graph_id, session_id, trace_id, nodes, edges, has_cycle, cycle_paths, last_updated
) VALUES (
  gen_random_uuid(),
  '$SESSION_ID'::uuid,
  '$TRACE_ID'::uuid,
  '[
    {"agent_id":"hierarchical_content_team","agent_name":"HierarchicalContentTeam","framework":"langgraph","total_cost_usd":0,"span_count":2,"evaluation_scores":{}},
    {"agent_id":"top_supervisor","agent_name":"top_supervisor","framework":"langgraph","total_cost_usd":0,"span_count":1,"evaluation_scores":{}}
  ]'::jsonb,
  '[{"from_agent":"hierarchical_content_team","to_agent":"top_supervisor","handoff_count":1}]'::jsonb,
  false,
  '[]'::jsonb,
  NOW()
);

INSERT INTO spans (
  span_id, trace_id, session_id, agent_id, agent_name, framework, operation_type,
  start_time, end_time, duration_ms, status, otel_attributes
) VALUES (
  gen_random_uuid(),
  '$TRACE_ID'::uuid,
  '$SESSION_ID'::uuid,
  'hierarchical_content_team',
  'HierarchicalContentTeam',
  'langgraph',
  'llm_call',
  NOW() - interval '90 seconds',
  NOW() - interval '60 seconds',
  30000,
  'ok',
  '{}'::jsonb
);
SQL
echo "Seeded workflow_traces / agent_graphs / spans for trace $TRACE_ID"
