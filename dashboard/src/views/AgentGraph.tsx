import { useEffect, useRef, type CSSProperties } from "react";
import { ReactFlow, Background, Controls, Handle, Position, type Node, type Edge, type NodeProps, type NodeTypes } from "@xyflow/react";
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

type AgentFlowNode = Node<AgentNodeData, "agentNode">;

/** Color of the border for a given set of evaluation scores. */
function scoreColor(scores: Record<string, number>): string {
  const vals = Object.values(scores);
  if (vals.length === 0) return "#9ca3af";
  const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
  if (avg >= 0.8) return "#4ade80";
  if (avg >= 0.5) return "#facc15";
  return "#f87171";
}

/** Deterministic pill color per framework so the badge is visually distinct. */
const FRAMEWORK_COLORS: Record<string, string> = {
  langgraph: "#4f46e5",
  autogen: "#059669",
  crewai: "#dc2626",
  "openai-agents": "#d97706",
  mcp: "#7c3aed",
  custom: "#6b7280",
};

function frameworkBadgeStyle(framework: string): CSSProperties {
  const bg = FRAMEWORK_COLORS[framework] ?? "#6b7280";
  return {
    display: "inline-block",
    marginTop: 4,
    padding: "1px 6px",
    borderRadius: 9999,
    fontSize: 10,
    fontWeight: 600,
    background: bg,
    color: "#fff",
    letterSpacing: "0.02em",
  };
}

/**
 * Custom react-flow node that renders the agent name plus a coloured
 * framework badge beneath it.
 */
function AgentNodeComponent({ data }: NodeProps<AgentFlowNode>) {
  const nodeData = data;
  return (
    <>
      <Handle type="target" position={Position.Top} />
      <div style={{ textAlign: "center", padding: "4px 8px" }}>
        <div style={{ fontWeight: 600, fontSize: 13 }}>{nodeData.label}</div>
        <span style={frameworkBadgeStyle(nodeData.framework)}>{nodeData.framework}</span>
      </div>
      <Handle type="source" position={Position.Bottom} />
    </>
  );
}

const NODE_TYPES = { agentNode: AgentNodeComponent } satisfies NodeTypes;

function toFlowNodes(nodes: AgentSummary[]): AgentFlowNode[] {
  return nodes.map((n, i) => ({
    id: n.agent_id,
    type: "agentNode",
    position: { x: 120 + (i % 4) * 220, y: 80 + Math.floor(i / 4) * 160 },
    style: {
      border: `2px solid ${scoreColor(n.evaluation_scores)}`,
      borderRadius: 8,
      padding: 4,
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

/**
 * Build a map from agent_id → framework for cross-framework edge detection.
 * Edges between agents with different frameworks are rendered as dashed lines
 * with a "cross-framework" label.
 */
function toFlowEdges(
  edges: AgentGraphData["edges"],
  frameworkByAgent: Map<string, string>,
): Edge[] {
  return edges.map((e, i) => {
    const fromFw = frameworkByAgent.get(e.from_agent);
    const toFw = frameworkByAgent.get(e.to_agent);
    const isCrossFramework = fromFw !== undefined && toFw !== undefined && fromFw !== toFw;

    const baseLabel = e.handoff_count != null ? `${e.handoff_count}×` : undefined;
    const label = isCrossFramework
      ? baseLabel
        ? `${baseLabel} ↔ cross-framework`
        : "↔ cross-framework"
      : baseLabel;

    return {
      id: `e-${i}`,
      source: e.from_agent,
      target: e.to_agent,
      label,
      animated: !isCrossFramework,
      style: isCrossFramework
        ? { strokeDasharray: "6 3", stroke: "#a78bfa", strokeWidth: 2 }
        : undefined,
      labelStyle: isCrossFramework
        ? { fontSize: 10, fill: "#a78bfa", fontWeight: 600 }
        : undefined,
    };
  });
}

interface Props {
  graph: AgentGraphData;
  sessionId?: string;
  onNodeClick?: (agentId: string) => void;
}

export function AgentGraph({ graph, sessionId, onNodeClick }: Props) {
  const frameworkByAgent = new Map(graph.nodes.map((n) => [n.agent_id, n.framework]));
  const nodes = toFlowNodes(graph.nodes);
  const edges = toFlowEdges(graph.edges, frameworkByAgent);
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
        nodeTypes={NODE_TYPES}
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
