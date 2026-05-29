import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api/client";
import { useAppStore } from "./store";
import { AgentGraph } from "./views/AgentGraph";
import { TraceTimeline } from "./views/TraceTimeline";
import { FailureAnalysis } from "./views/FailureAnalysis";
import { LoopAlerts } from "./views/LoopAlerts";
import { CostAttribution } from "./views/CostAttribution";
import { SessionAnalytics } from "./views/SessionAnalytics";
import { Tier4Usage } from "./views/Tier4Usage";
import { MemoryMap } from "./views/MemoryMap";
import { AISPMRisk } from "./views/AISPMRisk";
import { TraceExplorer } from "./views/TraceExplorer";
import { LatencyAnalytics } from "./views/LatencyAnalytics";
import { WorkflowPerformance } from "./views/WorkflowPerformance";
import { SlotRenderer } from "./plugins/registry";

const TABS = [
  { id: "performance", label: "Performance" },
  { id: "graph", label: "Agent Graph" },
  { id: "timeline", label: "Trace Timeline" },
  { id: "explorer", label: "Trace Explorer" },
  { id: "latency", label: "Latency" },
  { id: "failures", label: "Failure Analysis" },
  { id: "alerts", label: "Loop Alerts" },
  { id: "costs", label: "Cost Attribution" },
  { id: "analytics", label: "Session Analytics" },
  { id: "tier4", label: "Tier 4 Usage" },
  { id: "memory", label: "Memory Map" },
  { id: "aispm", label: "Security (AISPM)" },
] as const;

type TabId = (typeof TABS)[number]["id"];

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>("graph");
  const { selectedSessionId, setSelectedSessionId, selectedTraceId, setSelectedTraceId } =
    useAppStore();

  const { data: sessionsPage } = useQuery({
    queryKey: ["sessions"],
    queryFn: () => api.sessions.list({ limit: 50 }),
    refetchInterval: 10_000,
  });

  const { data: tracesPage } = useQuery({
    queryKey: ["traces", selectedSessionId],
    queryFn: () => api.traces.list({ session_id: selectedSessionId ?? undefined, limit: 50 }),
    enabled: !!selectedSessionId,
  });

  const { data: graph } = useQuery({
    queryKey: ["graph", selectedTraceId],
    queryFn: () => api.traces.graph(selectedTraceId!),
    enabled: !!selectedTraceId,
    refetchInterval: 5_000,
  });

  const sessions = sessionsPage?.items ?? [];
  const traces = tracesPage?.items ?? [];

  return (
    <div className="flex h-screen flex-col bg-slate-950 text-slate-100">
      {/* Header */}
      <header className="flex items-center gap-4 border-b border-slate-800 bg-slate-900 px-4 py-2">
        <span className="text-lg font-bold tracking-tight text-blue-400">PulseTrace</span>

        {/* Session selector */}
        <select
          className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-sm text-slate-200"
          value={selectedSessionId ?? ""}
          onChange={(e) => setSelectedSessionId(e.target.value || null)}
        >
          <option value="">— select session —</option>
          {sessions.map((s) => (
            <option key={s.session_id} value={s.session_id}>
              {s.session_id.slice(0, 8)}… ({s.status})
            </option>
          ))}
        </select>

        {/* Trace selector */}
        {traces.length > 0 && (
          <select
            className="rounded border border-slate-700 bg-slate-800 px-2 py-1 text-sm text-slate-200"
            value={selectedTraceId ?? ""}
            onChange={(e) => setSelectedTraceId(e.target.value || null)}
          >
            <option value="">— select trace —</option>
            {traces.map((t) => (
              <option key={t.trace_id} value={t.trace_id}>
                {t.trace_id.slice(0, 8)}… ({t.status})
              </option>
            ))}
          </select>
        )}

        <SlotRenderer slot="dashboard.tab" />
      </header>

      {/* Tabs */}
      <nav className="flex border-b border-slate-800 bg-slate-900/60 px-4">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            className={`px-4 py-2 text-sm font-medium transition-colors ${
              activeTab === tab.id
                ? "border-b-2 border-blue-400 text-blue-400"
                : "text-slate-400 hover:text-slate-200"
            }`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      {/* Content */}
      <main className="flex-1 overflow-auto">
        {activeTab === "performance" && (
          <WorkflowPerformance sessionId={selectedSessionId} />
        )}

        {activeTab === "graph" && (
          <div className="h-full p-4">
            {graph ? (
              <AgentGraph
                graph={graph}
                sessionId={selectedSessionId ?? undefined}
                onNodeClick={(id) => console.log("agent:", id)}
              />
            ) : (
              <div className="flex h-full items-center justify-center text-slate-500">
                {selectedTraceId ? "Loading graph…" : "Select a session and trace to view the agent graph."}
              </div>
            )}
          </div>
        )}

        {activeTab === "timeline" && selectedTraceId && (
          <TraceTimeline traceId={selectedTraceId} />
        )}
        {activeTab === "timeline" && !selectedTraceId && (
          <p className="p-4 text-slate-500">Select a trace to view its timeline.</p>
        )}

        {activeTab === "explorer" && <TraceExplorer sessionId={selectedSessionId} />}

        {activeTab === "latency" && <LatencyAnalytics sessionId={selectedSessionId} />}

        {activeTab === "failures" && selectedTraceId && (
          <FailureAnalysis traceId={selectedTraceId} />
        )}
        {activeTab === "failures" && !selectedTraceId && (
          <p className="p-4 text-slate-500">Select a trace to view failure analysis.</p>
        )}

        {activeTab === "alerts" && (
          <LoopAlerts sessionId={selectedSessionId ?? undefined} />
        )}

        {activeTab === "costs" && (
          <CostAttribution sessionId={selectedSessionId ?? undefined} />
        )}

        {activeTab === "analytics" && selectedSessionId && (
          <SessionAnalytics sessionId={selectedSessionId} />
        )}
        {activeTab === "analytics" && !selectedSessionId && (
          <p className="p-4 text-slate-500">Select a session to view analytics.</p>
        )}

        {activeTab === "tier4" && <Tier4Usage />}

        {activeTab === "memory" && selectedSessionId && (
          <MemoryMap sessionId={selectedSessionId} />
        )}
        {activeTab === "memory" && !selectedSessionId && (
          <p className="p-4 text-slate-500">Select a session to view shared-state memory map.</p>
        )}

        {activeTab === "aispm" && <AISPMRisk />}
      </main>
    </div>
  );
}
