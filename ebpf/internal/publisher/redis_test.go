package publisher_test

import (
	"context"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"

	"github.com/pulsetrace/pulsetrace/ebpf/correlator"
	"github.com/pulsetrace/pulsetrace/ebpf/internal/publisher"
)

func TestPublishEnriched(t *testing.T) {
	s := miniredis.RunT(t)
	t.Setenv("PULSETRACE_REDIS_URL", "redis://"+s.Addr())
	pub, err := publisher.NewKernelPublisherFromEnv()
	if err != nil {
		t.Fatal(err)
	}
	ke := &correlator.KernelEvent{
		PID:       42,
		EventType: correlator.EventExecve,
		Filename:  "/bin/sh",
		Timestamp: time.Now(),
	}
	en := correlator.EnrichedEvent{
		TraceID:     "t1",
		SpanID:      "s1",
		SyscallType: "execve",
		Raw:         ke,
	}
	if err := pub.PublishEnriched(context.Background(), en); err != nil {
		t.Fatal(err)
	}
	t.Log("published to miniredis at", s.Addr())
}
