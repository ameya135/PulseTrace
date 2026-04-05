import { useQuery } from "@tanstack/react-query";
import { http } from "../api/client";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  LineChart,
  Line,
} from "recharts";

interface Tier4UsageSummary {
  total_calls: number;
  total_cost_usd: number;
  total_input_tokens: number;
  total_output_tokens: number;
  by_provider: Record<
    string,
    {
      calls: number;
      cost_usd: number;
      input_tokens: number;
      output_tokens: number;
    }
  >;
}

interface Tier4DailyUsage {
  date: string;
  calls: number;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
}

interface Tier4UsageResponse {
  summary: Tier4UsageSummary;
  daily: Tier4DailyUsage[];
}

const tooltipStyle = {
  background: "#1e293b",
  border: "none",
  color: "#f1f5f9",
};

export function Tier4Usage() {
  const { data, isLoading } = useQuery({
    queryKey: ["tier4-usage"],
    queryFn: () =>
      http.get<Tier4UsageResponse>("/evaluations/tier4/usage").then((r) => r.data),
    refetchInterval: 30_000,
  });

  if (isLoading) {
    return <p className="p-4 text-slate-400">Loading Tier 4 usage data…</p>;
  }

  if (!data) {
    return <p className="p-4 text-slate-400">No Tier 4 usage data available.</p>;
  }

  const { summary, daily } = data;
  const barData = daily.map((d) => ({
    date: d.date.slice(5),
    calls: d.calls,
  }));
  const costData = daily.map((d) => ({
    date: d.date.slice(5),
    cost: Number(d.cost_usd.toFixed(6)),
  }));

  return (
    <div className="flex flex-col gap-6 p-4">
      <h2 className="text-lg font-semibold text-slate-100">Tier 4 LLM Fallback Usage</h2>

      {/* Summary cards */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <div className="rounded-lg border border-slate-700 bg-slate-800/60 p-3">
          <p className="text-xs text-slate-400">Total Calls</p>
          <p className="text-xl font-bold text-blue-400">{summary.total_calls}</p>
        </div>
        <div className="rounded-lg border border-slate-700 bg-slate-800/60 p-3">
          <p className="text-xs text-slate-400">Total Cost</p>
          <p className="text-xl font-bold text-emerald-400">
            ${summary.total_cost_usd.toFixed(6)}
          </p>
        </div>
        <div className="rounded-lg border border-slate-700 bg-slate-800/60 p-3">
          <p className="text-xs text-slate-400">Input Tokens</p>
          <p className="text-xl font-bold text-slate-200">
            {summary.total_input_tokens.toLocaleString()}
          </p>
        </div>
        <div className="rounded-lg border border-slate-700 bg-slate-800/60 p-3">
          <p className="text-xs text-slate-400">Output Tokens</p>
          <p className="text-xl font-bold text-slate-200">
            {summary.total_output_tokens.toLocaleString()}
          </p>
        </div>
      </div>

      {/* Charts */}
      <div className="flex flex-wrap gap-6">
        {/* Calls/day bar chart */}
        <div className="flex-1" style={{ minWidth: 300 }}>
          <p className="mb-1 text-sm text-slate-400">Calls / Day</p>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={barData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis dataKey="date" tick={{ fill: "#94a3b8", fontSize: 11 }} />
              <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
              <Tooltip contentStyle={tooltipStyle} />
              <Bar dataKey="calls" fill="#60a5fa" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        {/* Cost/day trend */}
        <div className="flex-1" style={{ minWidth: 300 }}>
          <p className="mb-1 text-sm text-slate-400">Cost / Day (USD)</p>
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={costData} margin={{ left: 0, right: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis dataKey="date" tick={{ fill: "#94a3b8", fontSize: 11 }} />
              <YAxis
                tickFormatter={(v: number) => `$${v}`}
                tick={{ fill: "#94a3b8", fontSize: 11 }}
              />
              <Tooltip
                formatter={(v: number) => [`$${v}`, "cost"]}
                contentStyle={tooltipStyle}
              />
              <Line type="monotone" dataKey="cost" stroke="#34d399" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Provider breakdown */}
      {Object.keys(summary.by_provider).length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold text-slate-300">Provider Breakdown</h3>
          <div className="overflow-x-auto rounded-lg border border-slate-700">
            <table className="w-full text-sm text-slate-300">
              <thead className="bg-slate-800 text-slate-400">
                <tr>
                  <th className="px-4 py-2 text-left">Provider</th>
                  <th className="px-4 py-2 text-right">Calls</th>
                  <th className="px-4 py-2 text-right">Input Tokens</th>
                  <th className="px-4 py-2 text-right">Output Tokens</th>
                  <th className="px-4 py-2 text-right">Cost (USD)</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(summary.by_provider).map(([provider, stats], i) => (
                  <tr
                    key={provider}
                    className={i % 2 === 0 ? "bg-slate-900" : "bg-slate-800/40"}
                  >
                    <td className="px-4 py-2 font-medium">{provider}</td>
                    <td className="px-4 py-2 text-right">{stats.calls}</td>
                    <td className="px-4 py-2 text-right">
                      {stats.input_tokens.toLocaleString()}
                    </td>
                    <td className="px-4 py-2 text-right">
                      {stats.output_tokens.toLocaleString()}
                    </td>
                    <td className="px-4 py-2 text-right font-mono">
                      ${stats.cost_usd.toFixed(6)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {summary.total_calls === 0 && (
        <p className="text-sm text-slate-500">
          No Tier 4 LLM calls have been made yet. Tier 4 activates when Tiers 1-3 produce
          inconclusive results and <code className="text-slate-400">PULSETRACE_EVAL_TIER_MAX</code>{" "}
          is set to 4 or higher.
        </p>
      )}
    </div>
  );
}
