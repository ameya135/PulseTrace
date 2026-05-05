# Module: React Dashboard

**Directory:** `dashboard/`
**Language:** TypeScript (React + Vite)
**Port:** :3000

---

## Purpose

The dashboard is PulseTrace's **visual interface** — a single-page application that presents agent graphs, trace timelines, failure analysis, alerts, cost breakdowns, session analytics, and security posture data. It updates in real-time via WebSocket connections.

---

## Application Structure (`App.tsx`)

The root component manages:
- **Session and trace selection** — dropdown selectors for navigating the data hierarchy.
- **Tabbed navigation** — 10 views accessible as tabs.
- **React Query** — prefetches sessions (10s polling), traces, and graph data.
- **Plugin slots** — renders registered third-party components via `SlotRenderer` at `dashboard.tab`.

---

## Views

### Agent Graph (`views/AgentGraph.tsx`)
Interactive **React Flow** visualization of the agent interaction graph. Nodes represent agents (sized by span count, colored by evaluation score). Edges represent handoffs, tool calls, and messages. Cross-framework edges are rendered as dashed lines. Cyclic edges are highlighted.

Live updates via WebSocket at `/ws/graph/{sessionId}` — when a `graph_update` message arrives, nodes and edges are merged into the existing graph.

Plugin slot: `graph.node.overlay` allows custom badges/overlays on graph nodes.

### Trace Timeline (`views/TraceTimeline.tsx`)
**Gantt-style** visualization of spans within a trace. Spans are ordered by parent-child relationship (tree order) and positioned by time. Color-coded by status (ok = green, error = red, timeout = yellow). Built with Recharts.

Plugin slot: `trace.timeline.annotation` for custom annotations.

### Failure Analysis (`views/FailureAnalysis.tsx`)
Error-focused trace view showing a **tree visualization** of failure propagation. Builds a parent-child tree from spans (using `pt.parent_span_id` from OTel attributes). Includes a RAG faithfulness evaluation panel when evaluation results of type `rag_faithfulness` are present.

### Loop Alerts (`views/LoopAlerts.tsx`)
Live alert feed combining:
- **REST backfill**: `GET /api/v1/alerts` for historical alerts.
- **WebSocket live feed**: `WS /ws/alerts` for real-time updates.
- Deduplication by `alert_id`. Highlights `loop_detected` alerts and shows `llm_free` badges.

### Cost Attribution (`views/CostAttribution.tsx`)
Cost analysis dashboard with:
- **Pie chart**: Cost distribution by agent or model.
- **Daily trend**: Line chart of cost over time.
- **Sortable table**: Per-agent cost breakdown with model, token counts, and USD.
- **Routing recommendations**: Per-agent suggestions for cheaper models with comparable quality.

Supports filters: model, agent, cost range, date range.

### Session Analytics (`views/SessionAnalytics.tsx`)
Session-level health visualization:
- **FSM state diagram**: Shows the session's current state (healthy/degraded/failing/ended) based on `session.status`.
- **CUSUM chart**: Plots cumulative sum of evaluation score deviations. The chart shows a threshold line at 3 — scores above this indicate a statistically significant quality shift.

### Memory Map (`views/MemoryMap.tsx`)
**Agent x context key matrix** for shared state debugging. Each cell shows the operation type (write/read/miss) with color coding. A timeline below shows the chronological sequence of context events. Sticky first column for agent names.

### AISPM Risk (`views/AISPMRisk.tsx`)
AI security posture dashboard showing risk scores, policy violations, and blast radius estimates per agent.

### Latency Analytics (`views/LatencyAnalytics.tsx`)
Latency distribution analysis across spans.

### Tier 4 Usage (`views/Tier4Usage.tsx`)
LLM fallback usage and cost tracking for Tier 4 evaluations.

### Trace Explorer (`views/TraceExplorer.tsx`)
Alternative trace browsing interface.

---

## API Client (`api/client.ts`)

Typed Axios client wrapping all REST endpoints. Provides TypeScript interfaces for all response types and a structured `api` object with methods grouped by domain (sessions, traces, agents, alerts, etc.). Uses `VITE_PULSETRACE_API_KEY` for auth header injection.

## WebSocket Client (`api/websocket.ts`)

`PulseTraceWS` — reconnecting WebSocket with exponential backoff (capped at 30s). `getWS(path)` returns a singleton instance per path. JSON parsing with fallback to raw data. Optional API key query parameter for auth.

## Plugin Registry (`plugins/registry.ts`)

Lightweight slot-based system: `registerPlugin(slot, component)`, `getPlugins(slot)`, `SlotRenderer` component. Predefined slots: `agent.detail.sidebar`, `trace.timeline.annotation`, `graph.node.overlay`, `dashboard.tab`.

---

## Where To Look

| File | Purpose |
|------|---------|
| `dashboard/src/App.tsx` | Root layout, tab navigation, data prefetch |
| `dashboard/src/views/AgentGraph.tsx` | React Flow graph with live WebSocket |
| `dashboard/src/views/TraceTimeline.tsx` | Gantt-style span timeline |
| `dashboard/src/views/CostAttribution.tsx` | Cost pie chart, trend, routing |
| `dashboard/src/views/SessionAnalytics.tsx` | FSM + CUSUM visualization |
| `dashboard/src/views/MemoryMap.tsx` | Shared state matrix view |
| `dashboard/src/api/client.ts` | Typed REST client |
| `dashboard/src/api/websocket.ts` | Reconnecting WebSocket |
| `dashboard/src/plugins/registry.ts` | Extension slot system |
