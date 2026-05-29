import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/client";

interface Props {
  sessionId?: string | null;
}

const FAILURE_COLORS = ["#f87171", "#fb923c", "#facc15", "#a78bfa", "#38bdf8"];

function percent(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

function dollars(value: number, digits = 4): string {
  return `$${value.toFixed(digits)}`;
}

function ms(value: number): string {
  return `${value.toFixed(0)}ms`;
}

function score(value: number): string {
  return value > 0 ? value.toFixed(2) : "—";
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-800/70 px-4 py-3">
      <p className="text-xs text-slate-400">{label}</p>
      <p className="mt-1 text-xl font-semibold text-slate-100">{value}</p>
    </div>
  );
}

export function WorkflowPerformance({ sessionId }: Props) {
  const [interval, setInterval] = useState<"hour" | "day">("day");
  const [model, setModel] = useState("");
  const [agentId, setAgentId] = useState("");

  const modelParam = model.trim() || undefined;
  const agentParam = agentId.trim() || undefined;

  const { data, isLoading } = useQuery({
    queryKey: ["analytics", "workflow-performance", sessionId, interval, modelParam, agentParam],
    queryFn: () =>
      api.analytics.workflowPerformance({
        session_id: sessionId ?? undefined,
        interval,
        limit: 90,
        model: modelParam,
        agent_id: agentParam,
      }),
  });

  const chartData = useMemo(
    () =>
      data?.series.map((p) => ({
        name: interval === "day" ? p.bucket.slice(0, 10) : p.bucket.slice(0, 13),
        bucket: p.bucket,
        throughput: p.throughput,
        errorRate: Number((p.error_rate * 100).toFixed(2)),
        successRate: Number((p.success_rate * 100).toFixed(2)),
        cost: Number(p.total_cost_usd.toFixed(6)),
        p50: Number(p.p50_latency_ms.toFixed(2)),
        p90: Number(p.p90_latency_ms.toFixed(2)),
        p99: Number(p.p99_latency_ms.toFixed(2)),
        quality: Number(p.avg_eval_score.toFixed(3)),
      })) ?? [],
    [data?.series, interval],
  );

  if (isLoading) return <p className="p-4 text-slate-400">Loading workflow performance…</p>;

  const summary = data?.summary;
  const hasData = !!summary && summary.trace_count > 0;

  return (
    <div className="flex flex-col gap-5 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold text-slate-100">Workflow Performance</h2>
        <div className="flex flex-wrap items-end gap-3 text-sm">
          <label className="flex flex-col gap-1 text-slate-400">
            Bucket
            <select
              className="rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
              value={interval}
              onChange={(e) => setInterval(e.target.value as "hour" | "day")}
            >
              <option value="day">day</option>
              <option value="hour">hour</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-slate-400">
            Model
            <input
              className="rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
              placeholder="optional"
              value={model}
              onChange={(e) => setModel(e.target.value)}
            />
          </label>
          <label className="flex flex-col gap-1 text-slate-400">
            Agent
            <input
              className="rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
              placeholder="agent_id"
              value={agentId}
              onChange={(e) => setAgentId(e.target.value)}
            />
          </label>
        </div>
      </div>

      {!hasData && (
        <div className="rounded-lg border border-slate-700 bg-slate-900 p-4 text-sm text-slate-400">
          No workflow performance data for this filter.
        </div>
      )}

      {summary && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Stat label="Success rate" value={percent(summary.success_rate)} />
          <Stat label="p99 latency" value={ms(summary.p99_latency_ms)} />
          <Stat label="Cost / run" value={dollars(summary.avg_cost_per_run)} />
          <Stat label="Quality" value={score(summary.avg_eval_score)} />
          <Stat label="Traces" value={String(summary.trace_count)} />
        </div>
      )}

      {chartData.length > 0 && (
        <div className="grid gap-5 xl:grid-cols-2">
          <section className="rounded-lg border border-slate-700 bg-slate-900/60 p-3">
            <h3 className="mb-2 text-sm font-semibold text-slate-300">Latency percentiles</h3>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={chartData} margin={{ left: 0, right: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
                <Tooltip contentStyle={{ background: "#1e293b", border: "none", color: "#f1f5f9" }} />
                <Legend wrapperStyle={{ color: "#94a3b8", fontSize: 12 }} />
                <Line type="monotone" dataKey="p50" name="p50 ms" stroke="#60a5fa" dot={false} />
                <Line type="monotone" dataKey="p90" name="p90 ms" stroke="#f472b6" dot={false} />
                <Line type="monotone" dataKey="p99" name="p99 ms" stroke="#facc15" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </section>

          <section className="rounded-lg border border-slate-700 bg-slate-900/60 p-3">
            <h3 className="mb-2 text-sm font-semibold text-slate-300">Throughput and errors</h3>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
                <Tooltip contentStyle={{ background: "#1e293b", border: "none", color: "#f1f5f9" }} />
                <Legend wrapperStyle={{ color: "#94a3b8", fontSize: 12 }} />
                <Bar dataKey="throughput" name="traces" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="errorRate" name="error %" fill="#f87171" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </section>

          <section className="rounded-lg border border-slate-700 bg-slate-900/60 p-3">
            <h3 className="mb-2 text-sm font-semibold text-slate-300">Cost and quality</h3>
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={chartData} margin={{ left: 0, right: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
                <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
                <Tooltip contentStyle={{ background: "#1e293b", border: "none", color: "#f1f5f9" }} />
                <Legend wrapperStyle={{ color: "#94a3b8", fontSize: 12 }} />
                <Line type="monotone" dataKey="cost" name="cost" stroke="#34d399" dot={false} />
                <Line type="monotone" dataKey="quality" name="quality" stroke="#a78bfa" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </section>

          <section className="rounded-lg border border-slate-700 bg-slate-900/60 p-3">
            <h3 className="mb-2 text-sm font-semibold text-slate-300">Failure modes</h3>
            {data?.failure_modes.length ? (
              <>
                <ResponsiveContainer width="100%" height={220}>
                  <PieChart>
                    <Pie data={data.failure_modes} dataKey="trace_count" nameKey="failure_mode" outerRadius={80}>
                      {data.failure_modes.map((_, i) => (
                        <Cell key={i} fill={FAILURE_COLORS[i % FAILURE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={{ background: "#1e293b", border: "none", color: "#f1f5f9" }} />
                    <Legend wrapperStyle={{ color: "#94a3b8", fontSize: 12 }} />
                  </PieChart>
                </ResponsiveContainer>
                <div className="mt-2 flex flex-wrap gap-2 text-xs">
                  {data.failure_modes.map((mode) => (
                    <span key={mode.failure_mode} className="rounded bg-slate-800 px-2 py-1 text-slate-300">
                      <span>{mode.failure_mode}</span>: {mode.trace_count}
                    </span>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-sm text-slate-500">No failing traces in this filter.</p>
            )}
          </section>
        </div>
      )}

      {data?.models.length ? (
        <section className="rounded-lg border border-slate-700 bg-slate-900/60 p-3">
          <h3 className="mb-2 text-sm font-semibold text-slate-300">Model breakdown</h3>
          <div className="flex flex-wrap gap-2 text-sm">
            {data.models.map((m) => (
              <span key={m.model} className="rounded border border-slate-700 bg-slate-800 px-3 py-1 text-slate-300">
                {m.model}: {m.span_count} spans / {dollars(m.total_cost_usd, 5)}
              </span>
            ))}
          </div>
        </section>
      ) : null}

      {data?.bottlenecks.length ? (
        <section className="overflow-x-auto rounded-lg border border-slate-700">
          <table className="w-full text-left text-sm text-slate-300">
            <thead className="bg-slate-800 text-slate-400">
              <tr>
                <th className="px-3 py-2">Agent</th>
                <th className="px-3 py-2">Framework</th>
                <th className="px-3 py-2 text-right">Spans</th>
                <th className="px-3 py-2 text-right">p95 latency</th>
                <th className="px-3 py-2 text-right">Errors</th>
                <th className="px-3 py-2 text-right">Cost</th>
                <th className="px-3 py-2 text-right">Quality</th>
              </tr>
            </thead>
            <tbody>
              {data.bottlenecks.map((agent, i) => (
                <tr key={agent.agent_id} className={i % 2 === 0 ? "bg-slate-900" : "bg-slate-800/40"}>
                  <td className="px-3 py-2 font-medium">{agent.agent_name}</td>
                  <td className="px-3 py-2 text-slate-400">{agent.framework}</td>
                  <td className="px-3 py-2 text-right">{agent.span_count}</td>
                  <td className="px-3 py-2 text-right">{ms(agent.p95_latency_ms)}</td>
                  <td className="px-3 py-2 text-right">{agent.error_count}</td>
                  <td className="px-3 py-2 text-right font-mono">{dollars(agent.total_cost_usd, 5)}</td>
                  <td className="px-3 py-2 text-right">{score(agent.avg_eval_score)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : null}
    </div>
  );
}
