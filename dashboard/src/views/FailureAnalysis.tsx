import { useQuery } from "@tanstack/react-query";
import { api, type Span } from "../api/client";

export interface CascadeNode {
  span: Span;
  children: CascadeNode[];
}

export function buildFailureTree(spans: Span[]): CascadeNode[] {
  const byId = new Map<string, CascadeNode>(
    spans.map((s) => [s.span_id, { span: s, children: [] }])
  );
  const roots: CascadeNode[] = [];

  for (const node of byId.values()) {
    const parentId =
      node.span.parent_span_id ??
      (node.span.otel_attributes["pt.parent_span_id"] as string | undefined);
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

function RagFaithfulnessPanel({
  rows,
}: {
  rows: Array<{
    span_id?: string;
    details?: Record<string, unknown>;
    score?: number | null;
  }>;
}) {
  return (
    <div className="mt-6 rounded-lg border border-emerald-800/50 bg-slate-900/80 p-4">
      <h3 className="mb-2 text-sm font-semibold text-emerald-200">RAG faithfulness</h3>
      <ul className="space-y-3 text-xs text-slate-300">
        {rows.map((ev, i) => {
          const d = ev.details ?? {};
          const agg = typeof d.aggregate_score === "number" ? d.aggregate_score : ev.score;
          const ents = Array.isArray(d.hallucinated_entities)
            ? (d.hallucinated_entities as string[])
            : [];
          const bm25 = Array.isArray(d.bm25_scores) ? (d.bm25_scores as number[]) : [];
          const cos = Array.isArray(d.chunk_cosine_scores) ? (d.chunk_cosine_scores as number[]) : [];
          return (
            <li key={i} className="rounded border border-slate-700 bg-slate-950/50 p-2">
              <div className="font-mono text-[10px] text-slate-500">span {ev.span_id?.slice(0, 8)}…</div>
              <div className="mt-1 flex flex-wrap gap-2">
                <span className="text-emerald-300">aggregate {(agg as number)?.toFixed?.(3) ?? agg}</span>
                {typeof d.supported_claim_ratio === "number" && (
                  <span>claims {(d.supported_claim_ratio as number).toFixed(2)}</span>
                )}
              </div>
              {bm25.length > 0 && (
                <div className="mt-1 text-slate-500">BM25: {bm25.map((x) => x.toFixed(2)).join(", ")}</div>
              )}
              {cos.length > 0 && (
                <div className="text-slate-500">cosine: {cos.map((x) => x.toFixed(2)).join(", ")}</div>
              )}
              {ents.length > 0 && (
                <div className="mt-1 text-amber-400">entities not in context: {ents.join(", ")}</div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function FailureAnalysis({ traceId }: Props) {
  const { data: spans = [], isLoading } = useQuery({
    queryKey: ["spans", traceId],
    queryFn: () => api.traces.spans(traceId),
    enabled: !!traceId,
  });

  const { data: evaluations = [] } = useQuery({
    queryKey: ["evaluations", traceId],
    queryFn: () => api.traces.evaluations(traceId),
    enabled: !!traceId,
  });

  if (isLoading) return <p className="p-4 text-slate-400">Loading spans…</p>;

  const errorSpans = spans.filter((s) => s.status === "error");
  const ragEvals = evaluations.filter(
    (e) => (e as { evaluation_type?: string }).evaluation_type === "rag_faithfulness"
  );

  if (errorSpans.length === 0 && ragEvals.length === 0) {
    return (
      <div className="p-4">
        <h2 className="mb-2 text-lg font-semibold text-slate-100">Failure Analysis</h2>
        <p className="text-green-400">✓ No errors detected in this trace.</p>
      </div>
    );
  }

  const roots = buildFailureTree(spans);

  return (
    <div className="p-4">
      <h2 className="mb-1 text-lg font-semibold text-slate-100">Failure Analysis</h2>
      {errorSpans.length > 0 && (
        <>
          <p className="mb-3 text-sm text-red-400">
            {errorSpans.length} error span{errorSpans.length !== 1 ? "s" : ""} detected
          </p>
          <div className="rounded-lg bg-slate-900 p-3">
            {roots.map((r) => (
              <TreeNode key={r.span.span_id} node={r} depth={0} />
            ))}
          </div>
        </>
      )}
      {errorSpans.length === 0 && <p className="mb-3 text-sm text-slate-400">No failing spans.</p>}
      {ragEvals.length > 0 && <RagFaithfulnessPanel rows={ragEvals} />}
    </div>
  );
}
