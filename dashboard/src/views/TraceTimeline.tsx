import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from "recharts";
import { useQuery } from "@tanstack/react-query";
import { api, type Span } from "../api/client";
import { SlotRenderer } from "../plugins/registry";

interface GanttRow {
  name: string;
  start: number;
  duration: number;
  status: string;
}

function statusColor(status: string): string {
  if (status === "error") return "#f87171";
  if (status === "ok") return "#4ade80";
  return "#94a3b8";
}

function orderSpansForTimeline(spans: Span[]): Array<{ span: Span; depth: number }> {
  const byParent = new Map<string | null, Span[]>();
  const spanIds = new Set(spans.map((span) => span.span_id));

  for (const span of spans) {
    const parentId = span.parent_span_id && spanIds.has(span.parent_span_id) ? span.parent_span_id : null;
    const siblings = byParent.get(parentId) ?? [];
    siblings.push(span);
    byParent.set(parentId, siblings);
  }

  for (const siblings of byParent.values()) {
    siblings.sort((a, b) => new Date(a.start_time).getTime() - new Date(b.start_time).getTime());
  }

  const ordered: Array<{ span: Span; depth: number }> = [];
  const visited = new Set<string>();

  const visit = (span: Span, depth: number) => {
    if (visited.has(span.span_id)) return;
    visited.add(span.span_id);
    ordered.push({ span, depth });
    for (const child of byParent.get(span.span_id) ?? []) {
      visit(child, depth + 1);
    }
  };

  for (const root of byParent.get(null) ?? []) {
    visit(root, 0);
  }

  for (const span of spans) {
    if (!visited.has(span.span_id)) {
      visit(span, 0);
    }
  }

  return ordered;
}

export function buildTimelineRows(spans: Span[]): GanttRow[] {
  if (spans.length === 0) return [];
  const t0 = Math.min(...spans.map((s) => new Date(s.start_time).getTime()));
  return orderSpansForTimeline(spans).map(({ span, depth }) => {
    const indent = "  ".repeat(depth);
    const s = span;
    const start = new Date(s.start_time).getTime() - t0;
    const end = s.end_time ? new Date(s.end_time).getTime() - t0 : start + (s.duration_ms ?? 50);
    return {
      name: `${indent}${s.agent_name} / ${s.operation_type}`,
      start,
      duration: Math.max(end - start, 1),
      status: s.status,
    };
  });
}

interface Props {
  traceId: string;
}

export function TraceTimeline({ traceId }: Props) {
  const { data: spans = [], isLoading } = useQuery({
    queryKey: ["spans", traceId],
    queryFn: () => api.traces.spans(traceId),
    enabled: !!traceId,
  });

  if (isLoading) return <p className="p-4 text-slate-400">Loading spans…</p>;
  if (spans.length === 0) return <p className="p-4 text-slate-400">No spans for this trace.</p>;

  const rows = buildTimelineRows(spans);
  const maxEnd = Math.max(...rows.map((r) => r.start + r.duration));

  return (
    <div className="flex flex-col gap-2 p-4">
      <h2 className="text-lg font-semibold text-slate-100">Trace Timeline</h2>
      <SlotRenderer slot="trace.timeline.annotation" props={{ traceId }} />
      <ResponsiveContainer width="100%" height={Math.max(rows.length * 36, 120)}>
        <BarChart
          layout="vertical"
          data={rows}
          margin={{ left: 160, right: 20, top: 4, bottom: 4 }}
        >
          <XAxis
            type="number"
            domain={[0, maxEnd]}
            tickFormatter={(v) => `${v}ms`}
            tick={{ fill: "#94a3b8", fontSize: 11 }}
          />
          <YAxis
            type="category"
            dataKey="name"
            width={150}
            tick={{ fill: "#cbd5e1", fontSize: 11 }}
          />
          <Tooltip
            formatter={(value: number) => [`${value}ms`, "duration"]}
            contentStyle={{ background: "#1e293b", border: "none", color: "#f1f5f9" }}
          />
          {/* Invisible bar to offset start position */}
          <Bar dataKey="start" stackId="g" fill="transparent" />
          <Bar dataKey="duration" stackId="g" radius={[2, 2, 2, 2]}>
            {rows.map((r, i) => (
              <Cell key={i} fill={statusColor(r.status)} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
