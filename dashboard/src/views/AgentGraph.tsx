import { useEffect, useRef } from "react";
import { ReactFlow, Background, Controls, type Node, type Edge } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { type AgentGraph as AgentGraphData, type AgentSummary } from "../api/client";
import { getWS } from "../api/websocket";
import { SlotRenderer } from "../plugins/registry";

interface AgentNodeData extends Record<string, unknown> {
  label: string;
  framework: string;
  totalCostUsd: number;
  spanCount: number;
  evaluationScores: Record<string, number>;
}

function scoreColor(scores: Record<string, number>): string {
  const vals = Object.values(scores);
  if (vals.length === 0) return "#9ca3af";
  const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
  if (avg >= 0.8) return "#4ade80";
  if (avg >= 0.5) return "#facc15";
  return "#f87171";
}

function toFlowNodes(nodes: AgentSummary[]): Node<AgentNodeData>[] {
  return nodes.map((n, i) => ({
    id: n.agent_id,
    position: { x: 120 + (i % 4) * 220, y: 80 + Math.floor(i / 4) * 160 },
    style: {
      border: `2px solid ${scoreColor(n.evaluation_scores)}`,
      borderRadius: 8,
      padding: 8,
      background: "#1e293b",
      color: "#f1f5f9",
      minWidth: 140,
    },
    data: {
      label: n.agent_name,
      framework: n.framework,
      totalCostUsd: n.total_cost_usd,
      spanCount: n.span_count,
      evaluationScores: n.evaluation_scores,
    },
  }));
}

function toFlowEdges(edges: AgentGraphData["edges"]): Edge[] {
  return edges.map((e, i) => ({
    id: `e-${i}`,
    source: e.from_agent,
    target: e.to_agent,
    label: e.handoff_count != null ? `${e.handoff_count}×` : undefined,
    animated: true,
  }));
}

interface Props {
  graph: AgentGraphData;
  sessionId?: string;
  onNodeClick?: (agentId: string) => void;
}

export function AgentGraph({ graph, sessionId, onNodeClick }: Props) {
  const nodes = toFlowNodes(graph.nodes);
  const edges = toFlowEdges(graph.edges);
  const wsRef = useRef<ReturnType<typeof getWS> | null>(null);

  useEffect(() => {
    if (!sessionId) return;
    const ws = getWS(`/ws/graph/${sessionId}`);
    wsRef.current = ws;
    return () => ws.disconnect();
  }, [sessionId]);

  return (
    <div className="relative h-full w-full" style={{ minHeight: 500 }}>
      {graph.has_cycle && (
        <div className="absolute top-2 left-2 z-10 rounded bg-red-600 px-3 py-1 text-sm font-semibold text-white shadow">
          ⚠ Cycle Detected — {graph.cycle_paths.length} path(s)
        </div>
      )}

      <ReactFlow
        nodes={nodes}
        edges={edges}
        fitView
        onNodeClick={(_ev, node) => onNodeClick?.(node.id)}
      >
        <Background />
        <Controls />
        <SlotRenderer slot="graph.node.overlay" />
      </ReactFlow>
    </div>
  );
}
