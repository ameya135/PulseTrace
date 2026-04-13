import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Alert } from "../api/client";
import { getWS } from "../api/websocket";

function severityClass(severity: string): string {
  if (severity === "critical") return "border-red-500 bg-red-900/30 text-red-300";
  if (severity === "warning") return "border-yellow-500 bg-yellow-900/30 text-yellow-300";
  return "border-slate-600 bg-slate-800 text-slate-300";
}

interface Props {
  sessionId?: string;
}

export function LoopAlerts({ sessionId }: Props) {
  const [liveAlerts, setLiveAlerts] = useState<Alert[]>([]);

  const { data: historical } = useQuery({
    queryKey: ["alerts", sessionId],
    queryFn: () =>
      api.alerts.list({ session_id: sessionId, limit: 100 }).then((r) => r.items),
    enabled: true,
  });

  useEffect(() => {
    const path = "/api/v1/ws/alerts";
    const ws = getWS(path);
    const apiKey = import.meta.env.VITE_PULSETRACE_API_KEY ?? "";
    ws.connect(
      path,
      (raw) => {
        const alert = raw as Alert;
        if (!sessionId || alert.session_id === sessionId) {
          setLiveAlerts((prev) => [alert, ...prev].slice(0, 200));
        }
      },
      apiKey || undefined,
    );
    return () => ws.disconnect();
  }, [sessionId]);

  const allAlerts = [...liveAlerts, ...(historical ?? [])];
  const llmFreeCount = allAlerts.filter((a) => a.llm_free).length;
  const loopAlerts = allAlerts.filter((a) => a.alert_type === "loop_detected");

  // Deduplicate by alert_id
  const seen = new Set<string>();
  const unique = allAlerts.filter((a) => {
    if (seen.has(a.alert_id)) return false;
    seen.add(a.alert_id);
    return true;
  });

  return (
    <div className="flex flex-col gap-4 p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold text-slate-100">Loop &amp; Anomaly Alerts</h2>
        <div className="flex gap-3">
          <div className="rounded-lg bg-emerald-900/40 px-3 py-1 text-sm text-emerald-300">
            🤖 LLM-Free Savings: <strong>{llmFreeCount}</strong> alerts
          </div>
          <div className="rounded-lg bg-orange-900/40 px-3 py-1 text-sm text-orange-300">
            🔁 Loops: <strong>{loopAlerts.length}</strong>
          </div>
        </div>
      </div>

      {unique.length === 0 && (
        <p className="text-slate-400">No alerts — live feed active.</p>
      )}

      <div className="flex flex-col gap-2 overflow-y-auto" style={{ maxHeight: 480 }}>
        {unique.map((a) => (
          <div
            key={a.alert_id}
            className={`rounded-lg border px-3 py-2 text-sm ${severityClass(a.severity)}`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium uppercase tracking-wide">
                {a.alert_type.replace(/_/g, " ")}
              </span>
              <span className="text-xs opacity-60">
                {new Date(a.timestamp).toLocaleTimeString()}
              </span>
            </div>
            <p className="mt-0.5 opacity-80">{a.message}</p>
            {a.llm_free && (
              <span className="mt-1 inline-block rounded bg-emerald-800 px-1.5 py-0.5 text-xs text-emerald-300">
                tier&lt;4
              </span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
