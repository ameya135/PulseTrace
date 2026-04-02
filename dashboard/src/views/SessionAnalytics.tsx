import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
  ResponsiveContainer,
} from "recharts";
import { useQuery } from "@tanstack/react-query";
import { api, type EvaluationResult } from "../api/client";

const FSM_STATES = ["initializing", "running", "degraded", "failed", "completed"] as const;
type FsmState = (typeof FSM_STATES)[number];

function fsmColor(state: FsmState): string {
  if (state === "completed") return "bg-green-700 text-green-200";
  if (state === "running") return "bg-blue-700 text-blue-200";
  if (state === "degraded") return "bg-yellow-700 text-yellow-200";
  if (state === "failed") return "bg-red-700 text-red-200";
  return "bg-slate-700 text-slate-300";
}

interface CusumPoint {
  index: number;
  score: number;
  cusum: number;
  alert: boolean;
}

function computeCusum(evals: EvaluationResult[], threshold = 3): CusumPoint[] {
  const scores = evals.filter((e) => e.score != null).map((e) => e.score as number);
  if (scores.length === 0) return [];

  const mean = scores.reduce((a, b) => a + b, 0) / scores.length;
  let cusum = 0;
  return scores.map((score, i) => {
    cusum = Math.max(0, cusum + (mean - score));
    return { index: i, score, cusum, alert: cusum > threshold };
  });
}

interface Props {
  sessionId: string;
}

export function SessionAnalytics({ sessionId }: Props) {
  const { data: session, isLoading: loadingSession } = useQuery({
    queryKey: ["session", sessionId],
    queryFn: () => api.sessions.get(sessionId),
    enabled: !!sessionId,
  });

  const { data: traces = [] } = useQuery({
    queryKey: ["session-traces", sessionId],
    queryFn: () => api.sessions.traces(sessionId),
    enabled: !!sessionId,
  });

  const firstTraceId = traces[0]?.trace_id;

  const { data: evals = [] } = useQuery({
    queryKey: ["evals", firstTraceId],
    queryFn: () => api.traces.evaluations(firstTraceId!),
    enabled: !!firstTraceId,
  });

  if (loadingSession) return <p className="p-4 text-slate-400">Loading session…</p>;
  if (!session) return <p className="p-4 text-slate-400">Select a session to view analytics.</p>;

  const fsmState = (session.status ?? "initializing") as FsmState;
  const cusumData = computeCusum(evals);
  const anomalyCount = cusumData.filter((p) => p.alert).length;

  return (
    <div className="flex flex-col gap-6 p-4">
      <h2 className="text-lg font-semibold text-slate-100">Session Analytics</h2>

      {/* FSM state strip */}
      <div>
        <p className="mb-2 text-sm text-slate-400">Session state machine</p>
        <div className="flex items-center gap-1">
          {FSM_STATES.map((s, i) => (
            <div key={s} className="flex items-center gap-1">
              <div
                className={`rounded px-3 py-1 text-xs font-semibold ${
                  s === fsmState ? fsmColor(s) : "bg-slate-800 text-slate-500"
                }`}
              >
                {s}
              </div>
              {i < FSM_STATES.length - 1 && (
                <span className="text-slate-600">→</span>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* CUSUM chart */}
      <div>
        <div className="mb-2 flex items-center justify-between">
          <p className="text-sm text-slate-400">CUSUM anomaly detection (score drift)</p>
          {anomalyCount > 0 && (
            <span className="rounded bg-orange-800 px-2 py-0.5 text-xs text-orange-300">
              {anomalyCount} anomal{anomalyCount === 1 ? "y" : "ies"}
            </span>
          )}
        </div>

        {cusumData.length === 0 ? (
          <p className="text-sm text-slate-500">No evaluation scores yet.</p>
        ) : (
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={cusumData} margin={{ left: 0, right: 8, top: 4, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis
                dataKey="index"
                tick={{ fill: "#94a3b8", fontSize: 11 }}
                label={{ value: "eval #", position: "insideBottomRight", fill: "#64748b", fontSize: 10 }}
              />
              <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
              <Tooltip
                contentStyle={{ background: "#1e293b", border: "none", color: "#f1f5f9" }}
              />
              <ReferenceLine y={3} stroke="#f87171" strokeDasharray="4 2" label={{ value: "threshold", fill: "#f87171", fontSize: 10 }} />
              <Line type="monotone" dataKey="score" stroke="#60a5fa" dot={false} name="score" />
              <Line type="monotone" dataKey="cusum" stroke="#fb923c" dot={false} name="CUSUM" />
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>

      {/* Summary */}
      <div className="grid grid-cols-3 gap-3">
        <Stat label="Traces" value={String(traces.length)} />
        <Stat
          label="Total Cost"
          value={session.total_cost_usd != null ? `$${session.total_cost_usd.toFixed(4)}` : "—"}
        />
        <Stat label="Spans" value={String(session.span_count ?? "—")} />
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-slate-800 px-4 py-3">
      <p className="text-xs text-slate-400">{label}</p>
      <p className="mt-1 text-xl font-semibold text-slate-100">{value}</p>
    </div>
  );
}
