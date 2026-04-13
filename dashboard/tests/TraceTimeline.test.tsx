import { describe, expect, it } from "vitest";
import { buildTimelineRows } from "../src/views/TraceTimeline";

describe("TraceTimeline", () => {
  it("orders child spans beneath their parents with indentation", () => {
    const rows = buildTimelineRows([
      {
        span_id: "root",
        trace_id: "trace-1",
        parent_span_id: null,
        session_id: "session-1",
        agent_id: "supervisor",
        agent_name: "Supervisor",
        framework: "langgraph",
        operation_type: "llm_call",
        start_time: "2026-04-11T10:00:00.000Z",
        end_time: "2026-04-11T10:00:01.000Z",
        duration_ms: 1000,
        status: "ok",
        input_tokens: null,
        output_tokens: null,
        cost_usd: null,
        otel_attributes: {},
      },
      {
        span_id: "child",
        trace_id: "trace-1",
        parent_span_id: "root",
        session_id: "session-1",
        agent_id: "research_lead",
        agent_name: "ResearchLead",
        framework: "langgraph",
        operation_type: "subagent_invocation",
        start_time: "2026-04-11T10:00:00.100Z",
        end_time: "2026-04-11T10:00:00.700Z",
        duration_ms: 600,
        status: "ok",
        input_tokens: null,
        output_tokens: null,
        cost_usd: null,
        otel_attributes: {},
      },
      {
        span_id: "grandchild",
        trace_id: "trace-1",
        parent_span_id: "child",
        session_id: "session-1",
        agent_id: "researcher",
        agent_name: "Researcher",
        framework: "langgraph",
        operation_type: "llm_call",
        start_time: "2026-04-11T10:00:00.200Z",
        end_time: "2026-04-11T10:00:00.500Z",
        duration_ms: 300,
        status: "ok",
        input_tokens: null,
        output_tokens: null,
        cost_usd: null,
        otel_attributes: {},
      },
    ]);

    expect(rows.map((row) => row.name)).toEqual([
      "Supervisor / llm_call",
      "  ResearchLead / subagent_invocation",
      "    Researcher / llm_call",
    ]);
  });
});
