import { useQuery } from "@tanstack/react-query";
import { api, type Span } from "../api/client";

interface CascadeNode {
  span: Span;
  children: CascadeNode[];
}

function buildTree(spans: Span[]): CascadeNode[] {
  const byId = new Map<string, CascadeNode>(
    spans.map((s) => [s.span_id, { span: s, children: [] }])
  );
  const roots: CascadeNode[] = [];

  for (const node of byId.values()) {
    const parentId = node.span.otel_attributes["pt.parent_span_id"] as string | undefined;
    if (parentId && byId.has(parentId)) {
      byId.get(parentId)!.children.push(node);
    } else {
      roots.push(node);
    }
  }
  return roots;
}

function TreeNode({ node, depth }: { node: CascadeNode; depth: number }) {
  const isError = node.span.status === "error";
  return (
    <div style={{ paddingLeft: depth * 20 }}>
      <div
        className={`mb-1 flex items-center gap-2 rounded px-2 py-1 text-sm ${
          isError ? "bg-red-900/50 text-red-300" : "bg-slate-800 text-slate-300"
        }`}
      >
        <span className={`text-xs font-mono ${isError ? "text-red-400" : "text-slate-500"}`}>
          {isError ? "✗" : "✓"}
        </span>
        <span className="font-medium">{node.span.agent_name}</span>
        <span className="text-slate-500">·</span>
        <span>{node.span.operation_type}</span>
        {node.span.duration_ms != null && (
          <span className="ml-auto text-xs text-slate-500">{node.span.duration_ms}ms</span>
        )}
      </div>
      {node.children.map((c) => (
        <TreeNode key={c.span.span_id} node={c} depth={depth + 1} />
      ))}
    </div>
  );
}

interface Props {
  traceId: string;
}

export function FailureAnalysis({ traceId }: Props) {
  const { data: spans = [], isLoading } = useQuery({
    queryKey: ["spans", traceId],
    queryFn: () => api.traces.spans(traceId),
    enabled: !!traceId,
  });

  if (isLoading) return <p className="p-4 text-slate-400">Loading spans…</p>;

  const errorSpans = spans.filter((s) => s.status === "error");
  if (errorSpans.length === 0) {
    return (
      <div className="p-4">
        <h2 className="mb-2 text-lg font-semibold text-slate-100">Failure Analysis</h2>
        <p className="text-green-400">✓ No errors detected in this trace.</p>
      </div>
    );
  }

  const roots = buildTree(spans);

  return (
    <div className="p-4">
      <h2 className="mb-1 text-lg font-semibold text-slate-100">Failure Analysis</h2>
      <p className="mb-3 text-sm text-red-400">
        {errorSpans.length} error span{errorSpans.length !== 1 ? "s" : ""} detected
      </p>
      <div className="rounded-lg bg-slate-900 p-3">
        {roots.map((r) => (
          <TreeNode key={r.span.span_id} node={r} depth={0} />
        ))}
      </div>
    </div>
  );
}
