import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { AgentGraph } from "../src/views/AgentGraph";

vi.mock("@xyflow/react", () => ({
  ReactFlow: ({ nodes }: { nodes: Array<{ id: string; data: { label: string } }> }) => (
    <div data-testid="react-flow">
      {nodes.map((n) => (
        <div key={n.id} data-testid={`node-${n.id}`}>
          {n.data.label}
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
});
