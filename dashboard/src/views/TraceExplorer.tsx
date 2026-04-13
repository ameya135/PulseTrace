import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

interface Props {
  sessionId?: string | null;
}

export function TraceExplorer({ sessionId }: Props) {
  const [status, setStatus] = useState("");
  const [minTotal, setMinTotal] = useState("");
  const [maxTotal, setMaxTotal] = useState("");

  const minC = minTotal.trim() !== "" && !Number.isNaN(parseFloat(minTotal)) ? parseFloat(minTotal) : undefined;
  const maxC = maxTotal.trim() !== "" && !Number.isNaN(parseFloat(maxTotal)) ? parseFloat(maxTotal) : undefined;

  const { data: page, isLoading } = useQuery({
    queryKey: ["traces-explorer", sessionId, status, minC, maxC],
    queryFn: () =>
      api.traces.list({
        session_id: sessionId ?? undefined,
        status: status.trim() || undefined,
        min_total_cost: minC,
        max_total_cost: maxC,
        limit: 100,
      }),
  });

  const rows = page?.items ?? [];

  return (
    <div className="flex flex-col gap-4 p-4">
      <h2 className="text-lg font-semibold text-slate-100">Trace Explorer</h2>
      <p className="text-sm text-slate-500">
        Filter workflow traces by session, status, and aggregate cost (from{" "}
        <code className="text-slate-400">workflow_traces.total_cost_usd</code>).
      </p>

      <div className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-700 bg-slate-900/50 p-3 text-sm">
        <label className="flex flex-col gap-1 text-slate-400">
          Status
          <input
            className="rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            placeholder="running | completed | failed"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-slate-400">
          Min total $
          <input
            type="number"
            step="any"
            className="w-32 rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            value={minTotal}
            onChange={(e) => setMinTotal(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-slate-400">
          Max total $
          <input
            type="number"
            step="any"
            className="w-32 rounded border border-slate-600 bg-slate-800 px-2 py-1 text-slate-200"
            value={maxTotal}
            onChange={(e) => setMaxTotal(e.target.value)}
          />
        </label>
      </div>

      {isLoading && <p className="text-slate-400">Loading traces…</p>}
      {!isLoading && rows.length === 0 && (
        <p className="text-slate-500">No traces match. Select a session or relax filters.</p>
      )}
      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-slate-700">
          <table className="w-full text-left text-sm text-slate-300">
            <thead className="bg-slate-800 text-slate-400">
              <tr>
                <th className="px-3 py-2">Trace</th>
                <th className="px-3 py-2">Session</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2 text-right">Total $</th>
                <th className="px-3 py-2 text-right">Agents</th>
                <th className="px-3 py-2">Start</th>
                <th className="px-3 py-2">End</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t, i) => (
                <tr key={t.trace_id} className={i % 2 === 0 ? "bg-slate-900" : "bg-slate-800/40"}>
                  <td className="px-3 py-2 font-mono text-xs">{t.trace_id.slice(0, 12)}…</td>
                  <td className="px-3 py-2 font-mono text-xs">{t.session_id.slice(0, 8)}…</td>
                  <td className="px-3 py-2">{t.status}</td>
                  <td className="px-3 py-2 text-right font-mono">
                    {t.total_cost_usd != null ? Number(t.total_cost_usd).toFixed(6) : "—"}
                  </td>
                  <td className="px-3 py-2 text-right">{t.agent_count ?? "—"}</td>
                  <td className="px-3 py-2 text-xs text-slate-400">{t.start_time}</td>
                  <td className="px-3 py-2 text-xs text-slate-400">{t.end_time ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
