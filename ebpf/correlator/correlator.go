// Package correlator maps kernel PIDs to PulseTrace trace/span IDs for eBPF events.
package correlator

import (
	"sync"
	"time"
)

// Event type constants matching the BPF sidecar program.
const (
	EventExecve = iota + 1
	EventOpen
	EventConnect
	EventClose
)

// KernelEvent is a syscall observation from the BPF perf buffer.
type KernelEvent struct {
	PID       int
	EventType int
	Filename  string
	Timestamp time.Time
	FD        uint32
	Port      uint16
	Addr      uint32 // IPv4 host order; 0 if unknown
}

// EnrichedEvent adds trace correlation when PID is registered.
type EnrichedEvent struct {
	TraceID     string
	SpanID      string
	SyscallType string
	Raw         *KernelEvent
}

// Correlator maintains PID → (trace_id, span_id) for the sidecar.
type Correlator struct {
	mu sync.RWMutex
	// pid -> mapping
	pidToTrace map[int]traceSpan
}

type traceSpan struct {
	traceID string
	spanID  string
}

// New builds an empty correlator.
func New() *Correlator {
	return &Correlator{pidToTrace: make(map[int]traceSpan)}
}

// RegisterTraceContext records that a process is executing work for a trace/span.
func (c *Correlator) RegisterTraceContext(pid int, traceID, spanID string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.pidToTrace[pid] = traceSpan{traceID: traceID, spanID: spanID}
}

// DeregisterTraceContext removes a PID mapping.
func (c *Correlator) DeregisterTraceContext(pid int) {
	c.mu.Lock()
	defer c.mu.Unlock()
	delete(c.pidToTrace, pid)
}

// Correlate enriches a kernel event when the PID is known.
func (c *Correlator) Correlate(event *KernelEvent) EnrichedEvent {
	out := EnrichedEvent{Raw: event, SyscallType: syscallName(event.EventType)}
	if event == nil {
		return out
	}
	c.mu.RLock()
	ts, ok := c.pidToTrace[event.PID]
	c.mu.RUnlock()
	if !ok {
		return out
	}
	out.TraceID = ts.traceID
	out.SpanID = ts.spanID
	return out
}

func syscallName(t int) string {
	switch t {
	case EventExecve:
		return "execve"
	case EventOpen:
		return "openat"
	case EventConnect:
		return "connect"
	case EventClose:
		return "close"
	default:
		return "unknown"
	}
}
