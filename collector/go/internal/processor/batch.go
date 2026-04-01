package processor

import (
	"context"
	"sync"
	"time"
)

// Publisher is the interface the batcher calls when a batch is ready.
type Publisher interface {
	Publish(ctx context.Context, spans []map[string]interface{}) error
}

// Batcher accumulates spans and flushes them to a Publisher after a configurable
// window elapses or the buffer reaches max size.
type Batcher struct {
	publisher Publisher
	window    time.Duration
	maxSize   int
	mu        sync.Mutex
	pending   []map[string]interface{}
	stopCh    chan struct{}
}

func NewBatcher(publisher Publisher, window time.Duration, maxSize int) *Batcher {
	b := &Batcher{
		publisher: publisher,
		window:    window,
		maxSize:   maxSize,
		pending:   make([]map[string]interface{}, 0, maxSize),
		stopCh:    make(chan struct{}),
	}
	go b.flushLoop()
	return b
}

func (b *Batcher) Add(span map[string]interface{}) {
	b.mu.Lock()
	b.pending = append(b.pending, span)
	shouldFlush := len(b.pending) >= b.maxSize
	b.mu.Unlock()
	if shouldFlush {
		b.Flush()
	}
}

func (b *Batcher) Flush() {
	b.mu.Lock()
	if len(b.pending) == 0 {
		b.mu.Unlock()
		return
	}
	batch := b.pending
	b.pending = make([]map[string]interface{}, 0, b.maxSize)
	b.mu.Unlock()
	_ = b.publisher.Publish(context.Background(), batch)
}

func (b *Batcher) flushLoop() {
	ticker := time.NewTicker(b.window)
	defer ticker.Stop()
	for {
		select {
		case <-ticker.C:
			b.Flush()
		case <-b.stopCh:
			return
		}
	}
}

func (b *Batcher) Stop() {
	close(b.stopCh)
}
