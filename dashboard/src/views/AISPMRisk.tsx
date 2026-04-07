import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

function riskHeat(risk: number): string {
  if (risk < 300) return "bg-emerald-900/50 text-emerald-200";
  if (risk < 600) return "bg-amber-900/50 text-amber-200";
  return "bg-red-900/50 text-red-200";
}

export function AISPMRisk() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["aispm-dashboard"],
    queryFn: () => api.aispm.dashboard(),
    refetchInterval: 15_000,
  });

  if (isLoading) return <p className="p-4 text-slate-400">Loading AISPM dashboard…</p>;
  if (error) return <p className="p-4 text-red-400">Failed to load AISPM data.</p>;
  if (!data) return null;

  const { risk_scores, policy_violations, summary } = data;

  return (
    <div className="flex h-full flex-col gap-4 overflow-auto p-4">
      <div>
        <h2 className="text-lg font-semibold text-slate-100">Security (AISPM)</h2>
        <p className="text-sm text-slate-500">
          Agent risk scores (0–1000), policy matches, and blast-radius context. Agents:{" "}
          {summary.agent_count}, max risk: {summary.max_risk_score.toFixed(0)}, policies:{" "}
          {summary.policy_count}
        </p>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3">
          <h3 className="mb-2 text-sm font-medium text-slate-300">Risk heatmap</h3>
          {risk_scores.length === 0 ? (
            <p className="text-sm text-slate-500">No agent span data yet.</p>
          ) : (
            <ul className="space-y-1 font-mono text-xs">
              {risk_scores.map((row) => (
                <li
                  key={row.agent_id}
                  className={`flex items-center justify-between rounded px-2 py-1 ${riskHeat(row.risk_score)}`}
                >
                  <span className="truncate">{row.agent_id}</span>
                  <span className="font-semibold">{row.risk_score.toFixed(0)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3">
          <h3 className="mb-2 text-sm font-medium text-slate-300">Policy violations</h3>
          {policy_violations.length === 0 ? (
            <p className="text-sm text-slate-500">No policy breaches (or no policies defined).</p>
          ) : (
            <ul className="space-y-1 text-xs text-slate-300">
              {policy_violations.map((v, i) => (
                <li key={i} className="rounded border border-slate-800 bg-slate-950/60 px-2 py-1">
                  <span className="font-mono text-slate-400">{v.agent_id}</span> — risk{" "}
                  {Number(v.risk_score).toFixed(0)} → <span className="text-amber-300">{v.action}</span>
                  {v.policy ? ` (${v.policy})` : ""}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3">
        <h3 className="mb-2 text-sm font-medium text-slate-300">Blast radius (latest graph)</h3>
        <p className="mb-2 text-xs text-slate-500">
          Select an agent in Agent Graph, then inspect downstream exposure via API:{" "}
          <code className="text-slate-400">GET /api/v1/aispm/blast-radius/&#123;agent_id&#125;</code>
        </p>
      </div>
    </div>
  );
}
