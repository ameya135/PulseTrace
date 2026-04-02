import axios from "axios";

const BASE = "/api/v1";

export const http = axios.create({ baseURL: BASE });

// ── Response types ────────────────────────────────────────────────────────────

export interface Span {
  span_id: string;
  trace_id: string;
  session_id: string;
  agent_id: string;
  agent_name: string;
  framework: string;
  operation_type: string;
  start_time: string;
  end_time: string | null;
  duration_ms: number | null;
  status: string;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_usd: number | null;
  otel_attributes: Record<string, unknown>;
}

export interface Trace {
  trace_id: string;
  session_id: string;
  start_time: string;
  end_time: string | null;
  status: string;
  total_cost_usd: number | null;
  agent_count: number | null;
}

export interface Session {
  session_id: string;
  start_time: string;
  end_time: string | null;
  status: string;
  total_cost_usd: number | null;
  span_count: number | null;
}

export interface AgentSummary {
  agent_id: string;
  agent_name: string;
  framework: string;
  total_cost_usd: number;
  span_count: number;
  evaluation_scores: Record<string, number>;
}

export interface GraphEdge {
  from_agent: string;
  to_agent: string;
  handoff_count?: number;
  edge_type?: string;
}

export interface AgentGraph {
  nodes: AgentSummary[];
  edges: GraphEdge[];
  has_cycle: boolean;
  cycle_paths: string[][];
}

export interface EvaluationResult {
  eval_id: string;
  span_id: string;
  trace_id: string;
  timestamp: string;
  tier_used: number;
  score: number | null;
  flags: string[];
  latency_ms: number | null;
  details: Record<string, unknown>;
}

export interface Alert {
  alert_id: string;
  session_id: string;
  alert_type: string;
  severity: string;
  message: string;
  timestamp: string;
  resolved: boolean;
  llm_free: boolean;
}

export interface PagedResult<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

// ── API helpers ───────────────────────────────────────────────────────────────

export const api = {
  sessions: {
    list: (params?: { limit?: number; offset?: number }) =>
      http.get<PagedResult<Session>>("/sessions", { params }).then((r) => r.data),
    get: (id: string) =>
      http.get<Session>(`/sessions/${id}`).then((r) => r.data),
    traces: (id: string) =>
      http.get<Trace[]>(`/sessions/${id}/traces`).then((r) => r.data),
  },

  traces: {
    list: (params?: { limit?: number; offset?: number; session_id?: string; status?: string }) =>
      http.get<PagedResult<Trace>>("/traces", { params }).then((r) => r.data),
    get: (id: string) =>
      http.get<Trace>(`/traces/${id}`).then((r) => r.data),
    spans: (id: string) =>
      http.get<Span[]>(`/traces/${id}/spans`).then((r) => r.data),
    graph: (id: string) =>
      http.get<AgentGraph>(`/traces/${id}/graph`).then((r) => r.data),
    evaluations: (id: string) =>
      http.get<EvaluationResult[]>(`/traces/${id}/evaluations`).then((r) => r.data),
  },

  agents: {
    list: (params?: { limit?: number; offset?: number; session_id?: string }) =>
      http.get<PagedResult<AgentSummary>>("/agents", { params }).then((r) => r.data),
    history: (id: string) =>
      http.get<EvaluationResult[]>(`/agents/${id}/history`).then((r) => r.data),
  },

  alerts: {
    list: (params?: { limit?: number; offset?: number; session_id?: string }) =>
      http.get<PagedResult<Alert>>("/alerts", { params }).then((r) => r.data),
  },
};
