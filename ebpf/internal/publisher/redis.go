// Package publisher sends enriched kernel events to Redis Streams.
package publisher

import (
	"context"
	"encoding/json"
	"fmt"
	"net/url"
	"os"
	"strings"

	"github.com/redis/go-redis/v9"

	"github.com/pulsetrace/pulsetrace/ebpf/correlator"
)

const (
	// StreamKernelEvents is the Redis stream for correlated syscall events.
	StreamKernelEvents = "pt:stream:kernel_events"
	streamMaxLen       = 100_000
)

// KernelPublisher publishes JSON payloads to pt:stream:kernel_events.
type KernelPublisher struct {
	client *redis.Client
}

// NewKernelPublisherFromEnv builds a client from PULSETRACE_REDIS_URL or PULSETRACE_REDIS_ADDR.
func NewKernelPublisherFromEnv() (*KernelPublisher, error) {
	c, err := redisClientFromEnv()
	if err != nil {
		return nil, err
	}
	return &KernelPublisher{client: c}, nil
}

// NewKernelPublisherWithClient is for tests.
func NewKernelPublisherWithClient(c *redis.Client) *KernelPublisher {
	return &KernelPublisher{client: c}
}

func redisClientFromEnv() (*redis.Client, error) {
	raw := strings.TrimSpace(os.Getenv("PULSETRACE_REDIS_URL"))
	if raw != "" {
		opts, err := redis.ParseURL(raw)
		if err != nil {
			return nil, fmt.Errorf("parse PULSETRACE_REDIS_URL: %w", err)
		}
		return redis.NewClient(opts), nil
	}
	addr := os.Getenv("PULSETRACE_REDIS_ADDR")
	if addr == "" {
		addr = "127.0.0.1:6379"
	}
	return redis.NewClient(&redis.Options{Addr: addr}), nil
}

// PublishEnriched writes one stream entry with JSON in field "data".
func (p *KernelPublisher) PublishEnriched(ctx context.Context, enriched correlator.EnrichedEvent) error {
	raw := enriched.Raw
	if raw == nil {
		return nil
	}
	payload := map[string]interface{}{
		"trace_id":     enriched.TraceID,
		"span_id":      enriched.SpanID,
		"syscall":      enriched.SyscallType,
		"pid":          raw.PID,
		"filename":     raw.Filename,
		"timestamp_ns": raw.Timestamp.UnixNano(),
		"fd":           raw.FD,
		"port":         raw.Port,
		"addr":         raw.Addr,
	}
	data, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	return p.client.XAdd(ctx, &redis.XAddArgs{
		Stream: StreamKernelEvents,
		Values: map[string]interface{}{"data": string(data)},
		MaxLen: streamMaxLen,
		Approx: true,
	}).Err()
}

// RedisAddrFromURL extracts host:port for logging (optional).
func RedisAddrFromURL(raw string) string {
	u, err := url.Parse(raw)
	if err != nil || u.Host == "" {
		return raw
	}
	return u.Host
}
