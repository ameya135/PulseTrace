import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

interface Props {
  sessionId: string;
}

const cellClass: Record<string, string> = {
  context_write: "bg-emerald-900/60 text-emerald-200",
  context_read: "bg-blue-900/60 text-blue-200",
  context_miss: "bg-red-900/60 text-red-200",
};

export function MemoryMap({ sessionId }: Props) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["memory-map", sessionId],
    queryFn: () => api.context.memoryMap(sessionId),
    enabled: !!sessionId,
  });

  if (isLoading) return <p className="p-4 text-slate-400">Loading memory map…</p>;
  if (error) return <p className="p-4 text-red-400">Failed to load memory map.</p>;
  if (!data) return null;

  const { agents, keys, matrix, timeline } = data;

  return (
    <div className="flex h-full flex-col gap-4 p-4">
      <div>
        <h2 className="text-lg font-semibold text-slate-100">Memory Map</h2>
        <p className="text-sm text-slate-500">
          Agents × context keys (write / read / miss). Session {sessionId.slice(0, 8)}…
        </p>
      </div>

      {agents.length === 0 && keys.length === 0 ? (
        <p className="text-slate-500">No shared-state events recorded for this session.</p>
      ) : (
        <div className="overflow-auto rounded-lg border border-slate-800">
          <table className="min-w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-900/80">
                <th className="sticky left-0 z-10 bg-slate-900 px-2 py-2 font-medium text-slate-400">
                  Agent
                </th>
                {keys.map((k) => (
                  <th key={k} className="max-w-[120px] truncate px-2 py-2 font-medium text-slate-400">
                    {k}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {agents.map((agent) => (
                <tr key={agent} className="border-b border-slate-800/80">
                  <td className="sticky left-0 bg-slate-950 px-2 py-1 font-mono text-slate-300">
                    {agent}
                  </td>
                  {keys.map((k) => {
                    const et = matrix[agent]?.[k];
                    const cls = et ? cellClass[et] ?? "bg-slate-800 text-slate-500" : "bg-slate-950";
                    return (
                      <td key={k} className={`px-1 py-1 text-center ${cls}`} title={et ?? "—"}>
                        {et ? et.replace("context_", "").slice(0, 1) : "·"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3">
        <h3 className="mb-2 text-sm font-medium text-slate-300">Timeline</h3>
        <ul className="max-h-48 space-y-1 overflow-y-auto font-mono text-[10px] text-slate-400">
          {timeline.slice(-50).map((ev, i) => (
            <li key={i}>
              <span className="text-slate-600">{String(ev.timestamp)}</span>{" "}
              <span className="text-slate-200">{String(ev.agent_id)}</span>{" "}
              <span className="text-blue-300">{String(ev.event_type)}</span> {String(ev.context_key)}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
