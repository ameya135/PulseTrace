import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/client";

interface Props {
  sessionId?: string | null;
}

export function LatencyAnalytics({ sessionId }: Props) {
  const [model, setModel] = useState("");
  const [interval, setInterval] = useState<"hour" | "day">("day");

  const modelParam = model.trim() || undefined;

  const { data, isLoading } = useQuery({
    queryKey: ["analytics", "latency", sessionId, modelParam, interval],
    queryFn: () =>
      api.analytics.latencySeries({
        session_id: sessionId ?? undefined,
        model: modelParam,
        interval,
        limit: 90,
      }),
  });

  const chartData =
    data?.points.map((p) => ({
      name: p.bucket.slice(0, 10),
      bucket: p.bucket,
      p50: Number(p.p50_ms.toFixed(2)),
      p90: Number(p.p90_ms.toFixed(2)),
      p99: Number(p.p99_ms.toFixed(2)),
      spans: p.span_count,
    })) ?? [];

  return (
    <div className="flex flex-col gap-4 p-4">
      <h2 className="text-lg font-semibold text-slate-100">Latency analytics</h2>
      <p className="text-sm text-slate-500">
        p50 / p90 / p99 span duration (ms) by time bucket from{" "}
        <code className="text-slate-400">spans</code>.
      </p>

      <div className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-700 bg-slate-900/50 p-3 text-sm">
        <label className="flex flex-col gap-1 text-slate-400">
          Model filter
          <input
            className="rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            placeholder="optional"
            value={model}
            onChange={(e) => setModel(e.target.value)}
          />
        </label>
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
      </div>

      {isLoading && <p className="text-slate-400">Loading latency series…</p>}
      {!isLoading && chartData.length === 0 && (
        <p className="text-slate-500">No duration data for this filter.</p>
      )}
      {chartData.length > 0 && (
        <ResponsiveContainer width="100%" height={320}>
          <LineChart data={chartData} margin={{ left: 8, right: 8 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
            <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 10 }} />
            <YAxis
              tick={{ fill: "#94a3b8", fontSize: 11 }}
              label={{ value: "ms", angle: -90, position: "insideLeft", fill: "#64748b" }}
            />
            <Tooltip
              labelFormatter={(_, payload) =>
                String((payload?.[0]?.payload as { bucket?: string })?.bucket ?? "")
              }
              contentStyle={{ background: "#1e293b", border: "none", color: "#f1f5f9" }}
            />
            <Legend wrapperStyle={{ color: "#94a3b8", fontSize: 12 }} />
            <Line type="monotone" dataKey="p50" name="p50 ms" stroke="#60a5fa" dot={false} />
            <Line type="monotone" dataKey="p90" name="p90 ms" stroke="#f472b6" dot={false} />
            <Line type="monotone" dataKey="p99" name="p99 ms" stroke="#facc15" dot={false} />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
