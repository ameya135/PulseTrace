import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { WorkflowPerformance } from "../src/views/WorkflowPerformance";
import { api } from "../src/api/client";

vi.mock("recharts", () => ({
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  LineChart: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  BarChart: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  PieChart: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  Line: () => null,
  Bar: () => null,
  Pie: () => null,
  Cell: () => null,
  XAxis: () => null,
  YAxis: () => null,
  CartesianGrid: () => null,
  Tooltip: () => null,
  Legend: () => null,
}));

vi.mock("../src/api/client", () => ({
  api: {
    analytics: {
      workflowPerformance: vi.fn(),
    },
  },
}));

function renderView() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <WorkflowPerformance sessionId="session-1" />
    </QueryClientProvider>,
  );
}

describe("WorkflowPerformance", () => {
  it("renders workflow performance KPIs and bottlenecks", async () => {
    vi.mocked(api.analytics.workflowPerformance).mockResolvedValue({
      interval: "day",
      filters: { session_id: "session-1" },
      summary: {
        trace_count: 3,
        success_rate: 0.667,
        error_rate: 0.333,
        total_spans: 9,
        total_cost_usd: 1.5,
        avg_cost_per_run: 0.5,
        p50_latency_ms: 100,
        p90_latency_ms: 200,
        p99_latency_ms: 300,
        avg_eval_score: 0.82,
      },
      series: [
        {
          bucket: "2026-05-29T00:00:00+00:00",
          trace_count: 3,
          throughput: 3,
          success_rate: 0.667,
          error_rate: 0.333,
          total_cost_usd: 1.5,
          p50_latency_ms: 100,
          p90_latency_ms: 200,
          p99_latency_ms: 300,
          avg_eval_score: 0.82,
        },
      ],
      failure_modes: [{ failure_mode: "timeout", trace_count: 1 }],
      models: [{ model: "gpt-4o-mini", span_count: 5, total_cost_usd: 0.75 }],
      bottlenecks: [
        {
          agent_id: "planner",
          agent_name: "Planner",
          framework: "langgraph",
          span_count: 4,
          avg_latency_ms: 120,
          p95_latency_ms: 240,
          total_cost_usd: 0.9,
          error_count: 1,
          avg_eval_score: 0.7,
        },
      ],
    });

    renderView();

    expect(await screen.findByText("Workflow Performance")).toBeInTheDocument();
    expect(await screen.findByText("66.7%")).toBeInTheDocument();
    expect(screen.getByText("$0.5000")).toBeInTheDocument();
    expect(screen.getByText("Planner")).toBeInTheDocument();
    expect(screen.getByText("timeout")).toBeInTheDocument();
  });
});
