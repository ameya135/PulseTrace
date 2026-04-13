package processor

import (
	"context"
	"log"
	"os"
	"strconv"
	"strings"
)

// AsyncPublisher queues Publish calls on a background goroutine so HTTP handlers return faster.
type AsyncPublisher struct {
	inner Publisher
	ch    chan []map[string]interface{}
}

func asyncQueueDepth() int {
	s := strings.TrimSpace(os.Getenv("PULSETRACE_ASYNC_REDIS_DEPTH"))
	if s == "" {
		return 1024
	}
	n, err := strconv.Atoi(s)
	if err != nil || n < 8 {
		return 1024
	}
	return n
}

func NewAsyncPublisher(inner Publisher) *AsyncPublisher {
	depth := asyncQueueDepth()
	a := &AsyncPublisher{
		inner: inner,
		ch:    make(chan []map[string]interface{}, depth),
	}
	go a.loop()
	return a
}

func (a *AsyncPublisher) loop() {
	for batch := range a.ch {
		if err := a.inner.Publish(context.Background(), batch); err != nil {
			log.Printf("WARN redis publish: %v", err)
		}
	}
}

func (a *AsyncPublisher) Publish(ctx context.Context, spans []map[string]interface{}) error {
	select {
	case a.ch <- spans:
		return nil
	default:
		log.Printf("WARN async redis queue full (%d); publishing synchronously", cap(a.ch))
		return a.inner.Publish(ctx, spans)
	}
}
