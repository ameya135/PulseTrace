import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { AgentGraph } from "../src/views/AgentGraph";

vi.mock("@xyflow/react", () => ({
  ReactFlow: ({
    nodes,
    edges,
  }: {
    nodes: Array<{ id: string; data: { label: string } }>;
    edges: Array<{ id: string; label?: string; style?: { strokeDasharray?: string } }>;
  }) => (
    <div data-testid="react-flow">
      {nodes.map((n) => (
        <div key={n.id} data-testid={`node-${n.id}`}>
          {n.data.label}
        </div>
      ))}
      {edges.map((e) => (
        <div key={e.id} data-testid={`edge-${e.id}`}>
          {e.label ?? "no-label"} / {e.style?.strokeDasharray ?? "solid"}
        </div>
      ))}
    </div>
  ),
  Background: () => null,
  Controls: () => null,
}));

describe("AgentGraph", () => {
  it("renders agent nodes", () => {
    const graph = {
      nodes: [
        {
          agent_id: "planner",
          agent_name: "PlannerAgent",
          framework: "langgraph",
          total_cost_usd: 0.05,
          span_count: 10,
          evaluation_scores: {},
        },
      ],
      edges: [],
      has_cycle: false,
      cycle_paths: [],
    };
    render(<AgentGraph graph={graph} />);
    expect(screen.getByTestId("react-flow")).toBeInTheDocument();
    expect(screen.getByTestId("node-planner")).toBeInTheDocument();
  });

  it("shows cycle warning badge when cycle detected", () => {
    const graph = {
      nodes: [
        {
          agent_id: "a",
          agent_name: "AgentA",
          framework: "langgraph",
          total_cost_usd: 0.01,
          span_count: 5,
          evaluation_scores: {},
        },
      ],
      edges: [],
      has_cycle: true,
      cycle_paths: [["a", "b", "a"]],
    };
    render(<AgentGraph graph={graph} />);
    expect(screen.getByText(/cycle detected/i)).toBeInTheDocument();
  });

  it("renders subagent tool-call edges with a dotted style", () => {
    const graph = {
      nodes: [
        {
          agent_id: "supervisor",
          agent_name: "Supervisor",
          framework: "langgraph",
          total_cost_usd: 0.01,
          span_count: 2,
          evaluation_scores: {},
        },
        {
          agent_id: "research_lead",
          agent_name: "ResearchLead",
          framework: "langgraph",
          total_cost_usd: 0.02,
          span_count: 3,
          evaluation_scores: {},
        },
      ],
      edges: [
        {
          from_agent: "supervisor",
          to_agent: "research_lead",
          edge_type: "tool_call",
          traversal_count: 1,
        },
      ],
      has_cycle: false,
      cycle_paths: [],
    };

    render(<AgentGraph graph={graph} />);

    expect(screen.getByTestId("edge-e-0")).toHaveTextContent(/tool call/i);
    expect(screen.getByTestId("edge-e-0")).toHaveTextContent("2 4");
  });
});
