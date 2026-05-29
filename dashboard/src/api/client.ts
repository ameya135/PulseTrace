import axios from "axios";

const BASE = "/api/v1";

export const http = axios.create({ baseURL: BASE });

const viteApiKey = import.meta.env.VITE_PULSETRACE_API_KEY as string | undefined;
if (viteApiKey) {
  http.defaults.headers.common["X-API-Key"] = viteApiKey;
}

// ── Response types ────────────────────────────────────────────────────────────

export interface Span {
  span_id: string;
  trace_id: string;
  parent_span_id: string | null;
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

export interface SpanCostRow {
  span_id: string;
  start_time: string;
  model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_usd: number | null;
}

export interface ModelCostSummary {
  model: string;
  span_count: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cost_usd: number;
}

export interface AgentCostBreakdown {
  agent_id: string;
  spans: SpanCostRow[];
  model_summary: ModelCostSummary[];
}

export interface RoutingRecommendation {
  model: string;
  estimated_savings_pct: number | null;
  quality_signal: number;
}

export interface AgentRoutingRecommendation {
  agent_id: string;
  current_model: string | null;
  quality_signal: number;
  recommendation: RoutingRecommendation | null;
}

export interface AgentCostPrediction {
  agent_id: string;
  predicted_cost_usd: number | null;
  based_on_spans: number;
}

export interface CostTrendPoint {
  bucket: string;
  total_cost_usd: number;
  span_count: number;
}

export interface CostTrendResponse {
  interval: "hour" | "day";
  session_id: string | null;
  points: CostTrendPoint[];
}

export interface LatencySeriesPoint {
  bucket: string;
  p50_ms: number;
  p90_ms: number;
  p99_ms: number;
  span_count: number;
}

export interface LatencySeriesResponse {
  interval: "hour" | "day";
  session_id: string | null;
  points: LatencySeriesPoint[];
}

export interface WorkflowPerformanceSummary {
  trace_count: number;
  success_rate: number;
  error_rate: number;
  total_spans: number;
  total_cost_usd: number;
  avg_cost_per_run: number;
  p50_latency_ms: number;
  p90_latency_ms: number;
  p99_latency_ms: number;
  avg_eval_score: number;
}

export interface WorkflowPerformancePoint {
  bucket: string;
  trace_count: number;
  throughput: number;
  success_rate: number;
  error_rate: number;
  total_cost_usd: number;
  p50_latency_ms: number;
  p90_latency_ms: number;
  p99_latency_ms: number;
  avg_eval_score: number;
}

export interface WorkflowFailureMode {
  failure_mode: string;
  trace_count: number;
}

export interface WorkflowModelBreakdown {
  model: string;
  span_count: number;
  total_cost_usd: number;
}

export interface WorkflowBottleneck {
  agent_id: string;
  agent_name: string;
  framework: string;
  span_count: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  total_cost_usd: number;
  error_count: number;
  avg_eval_score: number;
}

export interface WorkflowPerformanceResponse {
  interval: "hour" | "day";
  filters: Record<string, string | null>;
  summary: WorkflowPerformanceSummary;
  series: WorkflowPerformancePoint[];
  failure_modes: WorkflowFailureMode[];
  models: WorkflowModelBreakdown[];
  bottlenecks: WorkflowBottleneck[];
}

export interface GraphEdge {
  from_agent: string;
  to_agent: string;
  handoff_count?: number;
  traversal_count?: number;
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

export interface Tier4ProviderStats {
  calls: number;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
}

export interface Tier4UsageSummary {
  total_calls: number;
  total_cost_usd: number;
  total_input_tokens: number;
  total_output_tokens: number;
  by_provider: Record<string, Tier4ProviderStats>;
}

export interface Tier4DailyUsage {
  date: string;
  calls: number;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
}

export interface Tier4UsageResponse {
  summary: Tier4UsageSummary;
  daily: Tier4DailyUsage[];
}

export interface MemoryMapResponse {
  session_id: string;
  agents: string[];
  keys: string[];
  matrix: Record<string, Record<string, string>>;
  timeline: Array<Record<string, unknown>>;
}

export interface AISPMRiskRow {
  agent_id: string;
  risk_score: number;
  profile: Record<string, unknown>;
}

export interface AISPMViolation {
  agent_id: string;
  risk_score: number;
  action: string;
  policy: string | null;
  reason?: string | null;
}

export interface AISPMDashboardResponse {
  risk_scores: AISPMRiskRow[];
  policy_violations: AISPMViolation[];
  summary: {
    agent_count: number;
    max_risk_score: number;
    policy_count: number;
  };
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
    list: (params?: {
      limit?: number;
      offset?: number;
      session_id?: string;
      status?: string;
      min_total_cost?: number;
      max_total_cost?: number;
    }) => http.get<PagedResult<Trace>>("/traces", { params }).then((r) => r.data),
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
    list: (params?: {
      limit?: number;
      offset?: number;
      session_id?: string;
      model?: string;
      agent_id?: string;
    }) => http.get<PagedResult<AgentSummary>>("/agents", { params }).then((r) => r.data),
    history: (id: string) =>
      http.get<EvaluationResult[]>(`/agents/${id}/history`).then((r) => r.data),
    costBreakdown: (id: string) =>
      http.get<AgentCostBreakdown>(`/agents/${id}/cost-breakdown`).then((r) => r.data),
    routingRecommendation: (id: string) =>
      http.get<AgentRoutingRecommendation>(`/agents/${id}/routing-recommendation`).then((r) => r.data),
    costPrediction: (id: string) =>
      http.get<AgentCostPrediction>(`/agents/${id}/cost-prediction`).then((r) => r.data),
    costTrend: (params?: {
      session_id?: string;
      interval?: "hour" | "day";
      limit?: number;
      model?: string;
      agent_id?: string;
      min_cost_usd?: number;
      max_cost_usd?: number;
      start_after?: string;
      end_before?: string;
    }) => http.get<CostTrendResponse>("/agents/cost-trend", { params }).then((r) => r.data),
  },

  analytics: {
    latencySeries: (params?: {
      session_id?: string;
      model?: string;
      interval?: "hour" | "day";
      limit?: number;
    }) =>
      http.get<LatencySeriesResponse>("/analytics/latency-series", { params }).then((r) => r.data),
    workflowPerformance: (params?: {
      session_id?: string;
      workflow_name?: string;
      agent_id?: string;
      model?: string;
      interval?: "hour" | "day";
      limit?: number;
      start_after?: string;
      end_before?: string;
    }) =>
      http
        .get<WorkflowPerformanceResponse>("/analytics/workflow-performance", { params })
        .then((r) => r.data),
  },

  alerts: {
    list: (params?: { limit?: number; offset?: number; session_id?: string }) =>
      http.get<PagedResult<Alert>>("/alerts", { params }).then((r) => r.data),
  },

  tier4: {
    usage: () =>
      http.get<Tier4UsageResponse>("/evaluations/tier4/usage").then((r) => r.data),
  },

  context: {
    memoryMap: (sessionId: string) =>
      http.get<MemoryMapResponse>(`/context-events/memory-map/${sessionId}`).then((r) => r.data),
    list: (params?: { span_id?: string; session_id?: string; limit?: number; offset?: number }) =>
      http
        .get<{ items: unknown[]; total: number; limit: number; offset: number }>("/context-events", {
          params,
        })
        .then((r) => r.data),
  },

  aispm: {
    dashboard: () => http.get<AISPMDashboardResponse>("/aispm/dashboard").then((r) => r.data),
    riskScores: () =>
      http.get<{ items: AISPMRiskRow[]; total: number }>("/aispm/risk-scores").then((r) => r.data),
    blastRadius: (agentId: string, traceId?: string) =>
      http
        .get<{
          agent_id: string;
          affected_agents: string[];
          severity: string;
          edges: Array<{ from_agent: string; to_agent: string }>;
        }>(`/aispm/blast-radius/${agentId}`, { params: traceId ? { trace_id: traceId } : {} })
        .then((r) => r.data),
  },
};
