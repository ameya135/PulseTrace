import { describe, expect, it } from "vitest";
import { buildFailureTree } from "../src/views/FailureAnalysis";
import type { Span } from "../src/api/client";

function span(id: string, parent: string | null, name: string): Span {
  return {
    span_id: id,
    trace_id: "trace-1",
    parent_span_id: parent,
    session_id: "session-1",
    agent_id: id,
    agent_name: name,
    framework: "langgraph",
    operation_type: "llm_call",
    start_time: "2026-05-29T00:00:00Z",
    end_time: null,
    duration_ms: null,
    status: "ok",
    input_tokens: null,
    output_tokens: null,
    cost_usd: null,
    otel_attributes: {},
  };
}

describe("FailureAnalysis", () => {
  it("builds parent-child hierarchy from normalized parent_span_id", () => {
    const roots = buildFailureTree([
      span("root", null, "Root"),
      span("child", "root", "Child"),
      span("grandchild", "child", "Grandchild"),
    ]);

    expect(roots).toHaveLength(1);
    expect(roots[0].span.agent_name).toBe("Root");
    expect(roots[0].children[0].span.agent_name).toBe("Child");
    expect(roots[0].children[0].children[0].span.agent_name).toBe("Grandchild");
  });
});
