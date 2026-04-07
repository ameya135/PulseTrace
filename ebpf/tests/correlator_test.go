package correlator_test

import (
	"testing"
	"time"

	"github.com/pulsetrace/pulsetrace/ebpf/correlator"
)

func TestCorrelateKernelEventToSpan(t *testing.T) {
	c := correlator.New()
	c.RegisterTraceContext(12345, "trace-abc", "span-xyz")

	event := &correlator.KernelEvent{
		PID:       12345,
		EventType: correlator.EventExecve,
		Filename:  "/usr/bin/python3",
		Timestamp: time.Now(),
	}
	enriched := c.Correlate(event)
	if enriched.TraceID != "trace-abc" || enriched.SpanID != "span-xyz" || enriched.SyscallType != "execve" {
		t.Fatalf("unexpected enriched: %+v", enriched)
	}
}

func TestUnknownPIDReturnsUncorrelated(t *testing.T) {
	c := correlator.New()
	event := &correlator.KernelEvent{PID: 99999, EventType: correlator.EventOpen}
	enriched := c.Correlate(event)
	if enriched.TraceID != "" {
		t.Fatalf("expected empty trace id, got %q", enriched.TraceID)
	}
}
