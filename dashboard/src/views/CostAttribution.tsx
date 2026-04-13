import {
  PieChart,
  Pie,
  Cell,
  Tooltip,
  Legend,
  LineChart,
  Line,
  XAxis,
  YAxis,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import { useState } from "react";
import { useQuery, useQueries } from "@tanstack/react-query";
import { api } from "../api/client";

const COLORS = [
  "#60a5fa", "#34d399", "#f472b6", "#facc15", "#a78bfa",
  "#fb923c", "#38bdf8", "#4ade80", "#f87171", "#c084fc",
];

interface Props {
  sessionId?: string;
}

interface RoutingRecommendation {
  model: string;
  estimated_savings_pct: number | null;
  quality_signal: number;
}

interface RoutingRecommendationResponse {
  agent_id: string;
  current_model: string | null;
  quality_signal: number;
  recommendation: RoutingRecommendation | null;
}

export function CostAttribution({ sessionId }: Props) {
  const [modelFilter, setModelFilter] = useState("");
  const [agentFilter, setAgentFilter] = useState("");
  const [minCost, setMinCost] = useState("");
  const [maxCost, setMaxCost] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const modelParam = modelFilter.trim() || undefined;
  const agentParam = agentFilter.trim() || undefined;
  const minC = minCost.trim() !== "" && !Number.isNaN(parseFloat(minCost)) ? parseFloat(minCost) : undefined;
  const maxC = maxCost.trim() !== "" && !Number.isNaN(parseFloat(maxCost)) ? parseFloat(maxCost) : undefined;
  const startAfter = dateFrom ? `${dateFrom}T00:00:00Z` : undefined;
  const endBefore = dateTo ? `${dateTo}T23:59:59Z` : undefined;

  const { data: agentPage, isLoading } = useQuery({
    queryKey: ["agents", sessionId, modelParam, agentParam],
    queryFn: () =>
      api.agents
        .list({
          session_id: sessionId,
          model: modelParam,
          agent_id: agentParam,
          limit: 50,
        })
        .then((r) => r.items),
  });

  const { data: costTrend, isLoading: trendLoading } = useQuery({
    queryKey: [
      "agents",
      "cost-trend",
      sessionId,
      modelParam,
      agentParam,
      minC,
      maxC,
      startAfter,
      endBefore,
    ],
    queryFn: () =>
      api.agents.costTrend({
        session_id: sessionId,
        interval: "day",
        limit: 90,
        model: modelParam,
        agent_id: agentParam,
        min_cost_usd: minC,
        max_cost_usd: maxC,
        start_after: startAfter,
        end_before: endBefore,
      }),
  });

  const agents = agentPage ?? [];
  const total = agents.reduce((s, a) => s + a.total_cost_usd, 0);

  // Fetch routing recommendations for each agent in parallel
  const recommendationQueries = useQueries({
    queries: agents.map((a) => ({
      queryKey: ["routing-recommendation", a.agent_id],
      queryFn: () => api.agents.routingRecommendation(a.agent_id),
      enabled: agents.length > 0,
    })),
  });

  const recommendations: RoutingRecommendationResponse[] = recommendationQueries
    .map((q) => q.data)
    .filter((d): d is RoutingRecommendationResponse => d !== undefined && d.recommendation !== null);

  const pieData = agents.map((a) => ({
    name: a.agent_name,
    value: a.total_cost_usd,
  }));

  const tableRows = [...agents].sort((a, b) => b.total_cost_usd - a.total_cost_usd);

  const trendData =
    costTrend?.points?.map((p) => ({
      name: p.bucket.slice(0, 10),
      bucket: p.bucket,
      cost: Number(p.total_cost_usd.toFixed(6)),
      spans: p.span_count,
    })) ?? [];

  if (isLoading || trendLoading) return <p className="p-4 text-slate-400">Loading cost data…</p>;

  return (
    <div className="flex flex-col gap-6 p-4">
      <h2 className="text-lg font-semibold text-slate-100">Cost Attribution</h2>

      <div className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-700 bg-slate-900/50 p-3 text-sm">
        <label className="flex flex-col gap-1 text-slate-400">
          Model
          <input
            className="rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            placeholder="e.g. gpt-4o-mini"
            value={modelFilter}
            onChange={(e) => setModelFilter(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-slate-400">
          Agent id
          <input
            className="rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            placeholder="filter agent_id"
            value={agentFilter}
            onChange={(e) => setAgentFilter(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-slate-400">
          Min $ / span
          <input
            type="number"
            step="any"
            className="w-28 rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            value={minCost}
            onChange={(e) => setMinCost(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-slate-400">
          Max $ / span
          <input
            type="number"
            step="any"
            className="w-28 rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            value={maxCost}
            onChange={(e) => setMaxCost(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-slate-400">
          From (UTC day)
          <input
            type="date"
            className="rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-slate-400">
          To (UTC day)
          <input
            type="date"
            className="rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
          />
        </label>
      </div>

      {agents.length === 0 && <p className="text-slate-400">No agent data available.</p>}

      {agents.length > 0 && (
        <>
          <div className="flex flex-wrap gap-6">
            {/* Pie chart */}
            <div className="flex-1" style={{ minWidth: 260, maxWidth: 340 }}>
              <ResponsiveContainer width="100%" height={260}>
                <PieChart>
                  <Pie
                    data={pieData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    outerRadius={100}
                    label={({ name, percent }) =>
                      `${name} (${(percent * 100).toFixed(1)}%)`
                    }
                  >
                    {pieData.map((_, i) => (
                      <Cell key={i} fill={COLORS[i % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    formatter={(v: number) => [`$${v.toFixed(5)}`, "cost"]}
                    contentStyle={{ background: "#1e293b", border: "none", color: "#f1f5f9" }}
                  />
                  <Legend wrapperStyle={{ color: "#94a3b8", fontSize: 12 }} />
                </PieChart>
              </ResponsiveContainer>
            </div>

            {/* Cost over time (GET /api/v1/agents/cost-trend) */}
            <div className="flex-1" style={{ minWidth: 260 }}>
              <p className="mb-1 text-sm text-slate-400">
                Total cost by day (UTC)
                {sessionId ? " — this session" : " — all spans"}
              </p>
              {trendData.length === 0 ? (
                <p className="text-xs text-slate-500">No time-bucketed cost data yet.</p>
              ) : (
                <ResponsiveContainer width="100%" height={240}>
                  <LineChart data={trendData} margin={{ left: 0, right: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                    <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                    <YAxis
                      tickFormatter={(v) => `$${v}`}
                      tick={{ fill: "#94a3b8", fontSize: 11 }}
                    />
                    <Tooltip<number, string>
                      labelFormatter={(_, payload) =>
                        String(
                          (payload?.[0]?.payload as { bucket?: string } | undefined)?.bucket ?? "",
                        )
                      }
                      formatter={(v: number, name: string) =>
                        name === "cost"
                          ? [`$${v.toFixed(6)}`, "total cost"]
                          : [v, "spans"]
                      }
                      contentStyle={{ background: "#1e293b", border: "none", color: "#f1f5f9" }}
                    />
                    <Line type="monotone" dataKey="cost" stroke="#60a5fa" dot name="cost" />
                  </LineChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>

          {/* Table */}
          <div className="overflow-x-auto rounded-lg border border-slate-700">
            <table className="w-full text-sm text-slate-300">
              <thead className="bg-slate-800 text-slate-400">
                <tr>
                  <th className="px-4 py-2 text-left">Agent</th>
                  <th className="px-4 py-2 text-left">Framework</th>
                  <th className="px-4 py-2 text-right">Spans</th>
                  <th className="px-4 py-2 text-right">Cost (USD)</th>
                  <th className="px-4 py-2 text-right">% of Total</th>
                </tr>
              </thead>
              <tbody>
                {tableRows.map((a, i) => (
                  <tr
                    key={a.agent_id}
                    className={i % 2 === 0 ? "bg-slate-900" : "bg-slate-800/40"}
                  >
                    <td className="px-4 py-2 font-medium">{a.agent_name}</td>
                    <td className="px-4 py-2 text-slate-400">{a.framework}</td>
                    <td className="px-4 py-2 text-right">{a.span_count}</td>
                    <td className="px-4 py-2 text-right font-mono">
                      ${a.total_cost_usd.toFixed(5)}
                    </td>
                    <td className="px-4 py-2 text-right">
                      {total > 0 ? ((a.total_cost_usd / total) * 100).toFixed(1) : "0.0"}%
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot className="border-t border-slate-700 bg-slate-800 font-semibold">
                <tr>
                  <td className="px-4 py-2" colSpan={3}>
                    Total
                  </td>
                  <td className="px-4 py-2 text-right font-mono">${total.toFixed(5)}</td>
                  <td className="px-4 py-2 text-right">100%</td>
                </tr>
              </tfoot>
            </table>
          </div>

          {/* Routing Recommendations */}
          {recommendations.length > 0 && (
            <div className="mt-2">
              <h3 className="mb-2 text-sm font-semibold text-slate-300">
                Routing Recommendations
              </h3>
              <p className="mb-3 text-xs text-slate-500">
                Agents with quality signal &ge; 0.8 where a lower-cost model is available.
              </p>
              <div className="overflow-x-auto rounded-lg border border-slate-700">
                <table className="w-full text-sm text-slate-300">
                  <thead className="bg-slate-800 text-slate-400">
                    <tr>
                      <th className="px-4 py-2 text-left">Agent</th>
                      <th className="px-4 py-2 text-left">Current Model</th>
                      <th className="px-4 py-2 text-left">Recommended Model</th>
                      <th className="px-4 py-2 text-right">Quality Signal</th>
                      <th className="px-4 py-2 text-right">Est. Savings</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recommendations.map((rec, i) => (
                      <tr
                        key={rec.agent_id}
                        className={i % 2 === 0 ? "bg-slate-900" : "bg-slate-800/40"}
                      >
                        <td className="px-4 py-2 font-medium">{rec.agent_id}</td>
                        <td className="px-4 py-2 font-mono text-slate-400">
                          {rec.current_model ?? "—"}
                        </td>
                        <td className="px-4 py-2 font-mono text-emerald-400">
                          {rec.recommendation!.model}
                        </td>
                        <td className="px-4 py-2 text-right">
                          {(rec.quality_signal * 100).toFixed(0)}%
                        </td>
                        <td className="px-4 py-2 text-right font-semibold text-emerald-400">
                          {rec.recommendation!.estimated_savings_pct !== null
                            ? `${rec.recommendation!.estimated_savings_pct.toFixed(1)}%`
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
