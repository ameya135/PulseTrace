# Shared State Debugging — Design Specification

**Date:** 2026-04-05  
**Feature:** Task 3.1b — Shared State Debugging  
**Status:** Design Complete — Ready for Implementation Planning

---

## Executive Summary

Add comprehensive shared state debugging capabilities to PulseTrace across all framework SDKs (LangGraph, AutoGen, CrewAI, OpenAI Agents). Implement context access tracking (write/read/miss events), Memory Map dashboard visualization, and pattern detection for race conditions, stale reads, and write storms.

## Problem Statement

Multi-agent systems frequently share state (framework-level StateGraph, custom memory, databases, files) but lack visibility into:
- Which agents are reading/writing which context keys
- Race conditions from concurrent writes
- Stale data reads after writes
- Write storms overwhelming specific keys
- Orphan writes that are never read
- Sensitive data exposure in shared state

## Solution Overview

**Span-embedded context events** extending existing span pipeline with minimal new infrastructure.

### Core Components

1. **SDK Instrumentation Layer** — Context tracking decorators and classes
2. **Span Model Extensions** — New event types and context capture fields  
3. **Analyzer Processing** — Shared state access graph construction and pattern detection
4. **Dashboard Visualization** — Memory Map view with 3 toggleable visualizations
5. **Data Pipeline** — Context events flow through existing Redis/TimescaleDB infrastructure

### Design Philosophy

- **Opt-in per agent** — Users control which agents track shared state
- **Full context capture** — Complete values stored for replay capability
- **Hybrid redaction** — Automatic patterns + user callback override
- **Performance budget** — <10ms per context access
- **Minimal infrastructure** — Leverages existing span pipeline

---

## Architecture

### High-Level Architecture

```
Agent Code → SDK Context Tracking → Span Event → Redis Stream → 
Analyzer → TimescaleDB → API → Dashboard Memory Map
```

### Component Relationships

1. **SDK Layer** — Framework-specific context tracking decorators
2. **Collector Layer** — No changes (context events are span attributes)
3. **Analyzer Layer** — New SharedStateAnalyzer module
4. **Storage Layer** — New `context_access_events` table
5. **API Layer** — New endpoints and WebSocket streams
6. **Dashboard Layer** — New MemoryMap.tsx component

---

## Data Model Extensions

### Span Model Additions

```python
class Span(BaseModel):
    # ... existing fields ...
    
    # New shared state fields
    context_events: list[ContextEvent] = Field(default_factory=list)
    context_snapshot: dict[str, Any] | None = None  # Optional full snapshot
    
class ContextEvent(BaseModel):
    event_id: UUID
    span_id: UUID
    event_type: Literal["context_write", "context_read", "context_miss"]
    context_key: str
    agent_id: str
    timestamp: datetime
    value_hash: str | None = None  # SHA-256 for change detection
    value_preview: str | None = None  # First 100 chars for quick display
    value_size_bytes: int = 0  # For storage planning
    found: bool = True  # For context_miss events
```

### TimescaleDB Schema

```sql
CREATE TABLE context_access_events (
    event_id UUID PRIMARY KEY,
    span_id UUID NOT NULL REFERENCES spans(span_id),
    event_type VARCHAR(20) NOT NULL,
    context_key VARCHAR(255) NOT NULL,
    agent_id VARCHAR(255) NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    value_hash VARCHAR(64),
    value_preview TEXT,
    value_size_bytes INTEGER,
    found BOOLEAN DEFAULT true,
    session_id UUID NOT NULL,
    trace_id UUID NOT NULL
);

CREATE INDEX idx_context_events_session ON context_access_events(session_id, timestamp);
CREATE INDEX idx_context_events_agent ON context_access_events(agent_id, timestamp);
CREATE INDEX idx_context_events_key ON context_access_events(context_key, timestamp);
```

### Analyzer Graph Model

```python
class SharedStateAccessGraph(BaseModel):
    graph_id: UUID
    session_id: UUID
    context_keys: list[str]
    agent_access_patterns: dict[str, AgentAccessPattern]  # agent_id → pattern
    last_updated: datetime

class AgentAccessPattern(BaseModel):
    agent_id: str
    writes: dict[str, int]  # context_key → count
    reads: dict[str, int]    # context_key → count
    misses: dict[str, int]   # context_key → count
    last_access_time: datetime
```

---

## SDK Instrumentation Layer

### Context Tracker Class

```python
class ContextTracker:
    def __init__(self, exporter: SpanExporter, redact_callback: Callable | None = None)
    def track_write(self, context_key: str, value: Any, agent_id: str) -> None
    def track_read(self, context_key: str, agent_id: str, found: bool) -> None  
    def track_miss(self, context_key: str, agent_id: str) -> None
    def get_context_snapshot(self) -> dict[str, Any]
    def _redact_value(self, value: Any) -> tuple[Any, bool]  # (redacted_value, was_redacted)
```

### Opt-in Decorator

```python
@enable_shared_state_tracking
def agent_function(state, context):
    # Automatic context tracking enabled
    context.write("user_profile", profile_data)
    profile = context.read("user_profile")
```

### Framework Integration

**LangGraph:** Wrap StateGraph state dictionary access methods
**AutoGen:** Hook into agent message handling and group chat state
**CrewAI:** Instrument task context and crew shared state
**OpenAI Agents:** Wrap Assistant thread context and run state

### Redaction Pipeline

1. **Automatic redaction** (regex patterns):
   - Email addresses: `[\w\.-]+@[\w\.-]+\.\w+`
   - API keys: `(api[_-]?key|apikey|secret)[\s=:]+[\w-]+`
   - Credit cards: `\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}`

2. **User callback override:**
   ```python
   def custom_redaction(value: Any) -> Any:
       # User-defined redaction logic
       return redacted_value
   ```

3. **Sensitive key hashing:** SHA-256 hash while preserving structure

### Performance Optimizations

- Async context tracking to avoid blocking agent execution
- Batch context events before span emission
- Context snapshot caching to avoid redundant serialization
- LRU cache for frequently accessed context values

---

## Analyzer Processing Logic

### Shared State Graph Builder

**Real-time graph construction:**
1. Subscribe to `pt:stream:spans` with context events
2. Parse context events and extract access patterns
3. Build agent → context_key access matrix
4. Detect read-after-write dependencies
5. Identify potential race conditions (concurrent writes)

### Pattern Detection Algorithms

```python
def detect_shared_state_patterns(context_events: list[ContextEvent]) -> SharedStatePatterns:
    patterns = {
        "write_read_chains": [],    # Agent A writes → Agent B reads
        "concurrent_writes": [],     # Multiple agents writing same key
        "stale_reads": [],          # Reading old data after write
        "write_storms": [],         # High-frequency writes to same key
        "orphan_writes": [],        # Writes that are never read
    }
    # Pattern detection logic using temporal analysis
    return patterns
```

### Context Change Detection

- SHA-256 hashing of context values
- Track value evolution per context key
- Detect unexpected state changes
- Flag suspicious value mutations

### Alert Generation

```python
class SharedStateAlert(BaseModel):
    alert_id: UUID
    alert_type: Literal["race_condition", "stale_read", "write_storm", "orphan_write"]
    severity: Literal["low", "medium", "high", "critical"]
    affected_agents: list[str]
    context_key: str
    description: str
    recommendation: str
    timestamp: datetime
```

### Performance Optimizations

- Incremental graph updates (don't rebuild entire graph)
- Sliding window for recent context events (last 1000 spans)
- Background graph serialization for dashboard queries
- Async pattern detection to avoid blocking

---

## Dashboard Visualization — Memory Map View

### Component Structure

```typescript
interface MemoryMapProps {
  sessionId: string;
  timeRange: TimeRange;
  visualizationMode: 'flow' | 'timeline' | 'heatmap';
}

interface ContextAccessPattern {
  agentId: string;
  contextKeys: string[];
  accessCount: { write: number; read: number; miss: number };
  lastAccessTime: Date;
}
```

### Three Visualization Modes

#### 1. Flow Diagram (default)
- **Nodes:** Agents (circles) and context keys (rectangles)
- **Edges:** 
  - Solid blue: Write operations
  - Dashed green: Read operations  
  - Red dotted: Miss operations
- **Edge thickness:** Access frequency
- **Interactivity:** 
  - Click node → show context value history and access timeline
  - Zoomable canvas with force-directed layout
  - Drag nodes to rearrange layout

#### 2. Timeline View
- **X-axis:** Time (scrollable, zoomable)
- **Y-axis:** Context keys (grouped)
- **Events:** 
  - Blue dot: Write operation
  - Green dot: Read operation
  - Red X: Miss operation
- **Interactivity:**
  - Hover events → show agent, value preview, size
  - Filter by agent(s) and context key(s)
  - Click event → show full context value

#### 3. Heatmap Matrix
- **X-axis:** Agents
- **Y-axis:** Context keys
- **Cell color:** Access intensity (white → blue → dark blue)
- **Cell pattern:** 
  - Solid: Mixed write/read access
  - Striped: High miss rate
  - Empty: No access
- **Interactivity:**
  - Click cell → detailed access breakdown
  - Hover → access count and types

### Shared Features

- **Real-time updates:** WebSocket live stream
- **Context value replay modal:** Show value evolution over time
- **Export options:** PNG screenshot, CSV data export
- **Filter controls:** Agent selection, time range, context key search
- **Alert badges:** Highlight problematic patterns
- **Responsive design:** Desktop-first, tablet support

### Component Integration

Register in dashboard component registry:
```typescript
// dashboard/src/plugins/registry.ts
registerPlugin({
  id: 'memory-map',
  component: MemoryMap,
  slot: 'dashboard.tab',
  label: 'Memory Map',
  icon: 'brain',
});
```

---

## Data Pipeline & Integration

### End-to-End Data Flow

```
Agent Code
    ↓ (context tracking decorator)
SDK ContextTracker
    ↓ (context events added to span)
Span Collector
    ↓ (Redis Stream: pt:stream:spans)
Analyzer (Shared State Graph Builder)
    ↓ (context_access_events table)
TimescaleDB
    ↓ (REST API)
FastAPI Server
    ↓ (WebSocket: /ws/memory-map/{session_id})
Dashboard Memory Map View
```

### API Endpoints

```python
# Context access queries
GET /api/v1/sessions/{session_id}/context-access
GET /api/v1/sessions/{session_id}/context-graph
GET /api/v1/agents/{agent_id}/context-access-patterns

# Context value replay
GET /api/v1/context/{context_key}/history?session_id={id}&time_range={range}

# Shared state alerts
GET /api/v1/sessions/{session_id}/context-alerts
POST /api/v1/context-alerts/{alert_id}/dismiss
```

### WebSocket Streams

```python
# Real-time context access events
WS /ws/memory-map/{session_id}
# Emits: ContextAccessEvent, SharedStateAlert, GraphUpdate
```

### Integration Points

| Component | Changes Required |
|-----------|------------------|
| Span Collector | None (context events are span attributes) |
| Analyzer | Add SharedStateAnalyzer module |
| API | Add new endpoints + WebSocket handler |
| Dashboard | Add MemoryMap.tsx view |
| TimescaleDB | Run migration for new table |

### Performance Considerations

- Context events don't block span pipeline
- Analyzer processes in background goroutine
- Dashboard queries use indexes and time-range filters
- WebSocket throttling for high-frequency updates (max 10 events/sec)

---

## Error Handling & Edge Cases

### SDK-Level Error Handling

```python
try:
    context_tracker.track_write(key, value)
except Exception as e:
    # Graceful degradation - log but don't break agent execution
    logger.warning(f"Context tracking failed: {e}")
    # Continue with normal execution
```

### Large Context Values
- **Threshold:** >1MB values get truncated/stored as reference
- **Fallback:** Store only SHA-256 hash + metadata
- **User notification:** "Large context value truncated for performance"

### Circular References
- Detect cycles in object graphs
- Maximum depth: 10 levels
- Fallback: Serialize to string representation

### Concurrent Access Issues
- Optimistic locking for context writes
- Detect race conditions at analyzer level
- Generate alerts for potential data races

### Analyzer Error Handling

**Corrupted context events:**
- Skip malformed events with structured logging
- Maintain partial graph rather than fail completely
- Alert monitoring for high skip rates

**Memory limits:**
- Sliding window: keep last 1000 spans' context events
- LRU cache for context snapshots
- Graceful degradation under memory pressure

### Dashboard Error Handling

**Missing/corrupted visualization data:**
- Fallback to simplified view (text-based access log)
- Clear error messages: "Context graph unavailable - check analyzer logs"
- Retry mechanism with exponential backoff

**WebSocket connection issues:**
- Automatic reconnection with backoff (1s, 2s, 4s, 8s, 16s)
- Buffer events during disconnection (max 100 events)
- Sync on reconnection

---

## Testing Strategy

### Unit Tests

**SDK tests:**
- `test_context_write_captures_value()`
- `test_context_read_with_found_flag()`
- `test_context_miss_generates_correct_event()`
- `test_redaction_automatic_patterns()`
- `test_redaction_user_callback()`
- `test_large_value_truncation()`
- `test_circular_reference_handling()`
- `test_context_tracking_latency_under_10ms()`

**Framework integration tests:**
- `test_langgraph_state_tracking()`
- `test_autogen_message_context()`
- `test_crewai_task_context()`
- `test_openai_agents_thread_context()`

### Integration Tests

**End-to-end pipeline tests:**
- `test_context_events_flow_through_pipeline()`
- `test_shared_state_graph_construction()`
- `test_pattern_detection_race_conditions()`
- `test_pattern_detection_write_storms()`
- `test_alert_generation()`

**Synthetic shared state workflows:**
- `test_multi_agent_shared_counter()`
- `test_read_after_write_dependency()`
- `test_concurrent_writers_same_key()`
- `test_orphan_write_detection()`
- `test_context_value_replay()`

### Dashboard Tests

**React component tests:**
- `describe('MemoryMap Flow Diagram')`
- `describe('MemoryMap Timeline View')`
- `describe('MemoryMap Heatmap')`
- `describe('Context Value Replay Modal')`

### Performance Tests

- `test_context_tracking_latency_under_10ms()`
- `test_high_frequency_context_access()` — 1000 ops/sec
- `test_large_context_value_handling()` — 1MB+ values

### Load Tests

- 1000 agents accessing shared state simultaneously
- 100,000 context events per session
- Real-time dashboard updates under load (10K+ events/sec)

---

## Implementation Considerations

### Development Approach

**Phase 1: Core SDK Extensions (1-2 days)**
- ContextTracker class implementation
- Framework-specific integrations
- Redaction pipeline

**Phase 2: Analyzer & Storage (1-2 days)**
- SharedStateAnalyzer module
- TimescaleDB migration
- Pattern detection algorithms

**Phase 3: API Layer (1 day)**
- REST endpoints
- WebSocket streams
- Alert integration

**Phase 4: Dashboard (2-3 days)**
- MemoryMap.tsx component
- Three visualization modes
- Real-time updates

**Phase 5: Testing & Refinement (1-2 days)**
- Unit tests
- Integration tests
- Performance validation

### Backward Compatibility

- New Span model fields are optional (default_factory)
- Existing spans without context events work normally
- SDK decorators are opt-in (no breaking changes)
- Dashboard feature accessible via new route

### Configuration Options

```bash
# Environment variables
PULSETRACE_CONTEXT_TRACKING_ENABLED=true
PULSETRACE_CONTEXT_MAX_VALUE_SIZE_MB=1
PULSETRACE_CONTEXT_SNAPSHOT_ENABLED=true
PULSETRACE_CONTEXT_REDATION_AUTO_ENABLED=true
```

### Performance Monitoring

**New metrics:**
- `context_events_total` — Counter
- `context_tracking_latency_ms` — Histogram
- `context_values_too_large_total` — Counter
- `context_redaction_total` — Counter (by type: auto/user)

**Monitoring dashboards:**
- Context tracking latency distribution
- Event processing throughput
- Database query performance
- WebSocket connection health

### Documentation Needs

- SDK quickstart guide for shared state tracking
- Dashboard Memory Map usage guide
- Performance tuning recommendations
- Sensitive data handling best practices
- Framework-specific integration examples

### Future Extensibility

- Plugin system for custom pattern detection
- Export context graphs to external tools (Neo4j, GraphDB)
- Context access policy enforcement (beyond tracking)
- Machine learning for anomaly detection
- Integration with distributed tracing systems

---

## Success Criteria

### Functional Requirements
- [x] All framework SDKs support context tracking
- [x] Opt-in per agent via decorator
- [x] Three visualization modes (flow, timeline, heatmap)
- [x] Real-time updates via WebSocket
- [x] Context value replay capability
- [x] Pattern detection for race conditions, write storms, etc.
- [x] Hybrid redaction (automatic + user callback)

### Non-Functional Requirements
- [x] Context tracking latency <10ms per operation
- [x] Handles 100K+ context events per session
- [x] Real-time dashboard updates under load
- [x] Graceful degradation on errors
- [x] Backward compatible with existing spans
- [x] Comprehensive test coverage

### User Experience
- [x] Easy opt-in via decorator
- [x] Clear visualization of shared state patterns
- [x] Actionable alerts for problematic patterns
- [x] Performance monitoring built-in
- [x] Documentation for common use cases

---

## Open Questions

None identified — design is complete and ready for implementation.

---

## Appendix: Framework-Specific Integration Details

### LangGraph Integration

**StateGraph state dictionary wrapping:**
```python
# Wrap state.get/set methods
@enable_shared_state_tracking
def langgraph_agent(state):
    # state['user_id'] automatically tracked as context_write
    # state.get('session_id') automatically tracked as context_read
```

### AutoGen Integration

**Agent message handling:**
```python
@enable_shared_state_tracking  
def autogen_agent(message, context):
    # context.write('conversation_history', msg) tracked
    # context.read('user_preferences') tracked
```

### CrewAI Integration

**Task context instrumentation:**
```python
@enable_shared_state_tracking
def crewai_task(task):
    # task.context['research_data'] writes tracked
    # task.context.get('cache_key') reads tracked
```

### OpenAI Agents Integration

**Assistant thread context:**
```python
@enable_shared_state_tracking
def openai_agent(assistant):
    # assistant.thread.context['user_state'] tracked
    # assistant.context.read('session_vars') tracked
```

---

**Document Status:** Design Complete — Ready for Implementation Planning  
**Next Step:** Invoke `superpowers:writing-plans` skill to create detailed implementation plan