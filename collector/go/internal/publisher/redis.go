package publisher

import (
	"context"
	"encoding/json"

	"github.com/redis/go-redis/v9"
)

const (
	StreamSpans  = "pt:stream:spans"
	StreamEvents = "pt:stream:events"
	StreamMaxLen = 100_000
)

// eventOperationTypes lists operation types that should fan out to pt:stream:events.
var eventOperationTypes = map[string]bool{
	"tool_call":           true,
	"subagent_invocation": true,
	"handoff":             true,
	"message_send":        true,
	"message_receive":     true,
	"state_update":        true,
}

// RedisPublisher publishes spans to Redis Streams.
type RedisPublisher struct {
	client *redis.Client
}

func NewRedisPublisher(addr string) *RedisPublisher {
	return &RedisPublisher{
		client: redis.NewClient(&redis.Options{Addr: addr}),
	}
}

// NewRedisPublisherWithClient creates a publisher using an existing Redis client (for testing).
func NewRedisPublisherWithClient(client *redis.Client) *RedisPublisher {
	return &RedisPublisher{client: client}
}

func enrichOperationType(span map[string]interface{}) {
	if _, ok := span["operationType"]; ok {
		return
	}
	if v := getAttr(span, "pt.operation.type"); v != nil {
		if s, ok := v.(string); ok {
			span["operationType"] = s
			return
		}
	}
	if v := getAttr(span, "gen_ai.operation.name"); v != nil {
		if s, ok := v.(string); ok {
			span["operationType"] = s
		}
	}
}

func (p *RedisPublisher) Publish(ctx context.Context, spans []map[string]interface{}) error {
	pipe := p.client.Pipeline()
	for _, span := range spans {
		enrichOperationType(span)
		data, err := json.Marshal(span)
		if err != nil {
			continue
		}
		pipe.XAdd(ctx, &redis.XAddArgs{
			Stream: StreamSpans,
			Values: map[string]interface{}{"data": string(data)},
			MaxLen: StreamMaxLen,
			Approx: true,
		})
		// Fan out lifecycle events
		if opType, ok := span["operationType"].(string); ok && eventOperationTypes[opType] {
			p.publishEvent(ctx, pipe, span)
		}
	}
	_, err := pipe.Exec(ctx)
	return err
}

func (p *RedisPublisher) publishEvent(ctx context.Context, pipe redis.Pipeliner, span map[string]interface{}) {
	eventType := getAttr(span, "pt.operation.type")
	if eventType == nil {
		if op, ok := span["operationType"].(string); ok {
			eventType = op
		}
	}
	event := map[string]interface{}{
		"span_id":    span["spanId"],
		"trace_id":   span["traceId"],
		"session_id": getAttr(span, "pt.session.id"),
		"agent_id":   getAttr(span, "pt.agent.id"),
		"event_type": eventType,
		"target_agent_id": firstNonNil(
			getAttr(span, "pt.handoff.target"),
			getAttr(span, "pt.subagent.id"),
		),
	}
	data, _ := json.Marshal(event)
	pipe.XAdd(ctx, &redis.XAddArgs{
		Stream: StreamEvents,
		Values: map[string]interface{}{"data": string(data)},
		MaxLen: StreamMaxLen,
		Approx: true,
	})
}

func getAttr(span map[string]interface{}, key string) interface{} {
	attrs, ok := span["attributes"].([]interface{})
	if !ok {
		return nil
	}
	for _, a := range attrs {
		attr, ok := a.(map[string]interface{})
		if !ok {
			continue
		}
		if attr["key"] == key {
			if val, ok := attr["value"].(map[string]interface{}); ok {
				return val["stringValue"]
			}
		}
	}
	return nil
}

func firstNonNil(values ...interface{}) interface{} {
	for _, value := range values {
		if value != nil {
			return value
		}
	}
	return nil
}
