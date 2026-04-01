package publisher

import (
	"context"
	"sync"
)

// MockPublisher is a test double for the Publisher interface.
type MockPublisher struct {
	mu           sync.Mutex
	published    [][]map[string]interface{}
	streamCounts map[string]int64
}

func NewMockPublisher() *MockPublisher {
	return &MockPublisher{streamCounts: make(map[string]int64)}
}

func (m *MockPublisher) Publish(ctx context.Context, spans []map[string]interface{}) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.published = append(m.published, spans)
	m.streamCounts["pt:stream:spans"]++
	return nil
}

func (m *MockPublisher) PublishCount() int {
	m.mu.Lock()
	defer m.mu.Unlock()
	return len(m.published)
}

func (m *MockPublisher) XAddCount(stream string) int64 {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.streamCounts[stream]
}

func (m *MockPublisher) RecordEvent(stream string) {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.streamCounts[stream]++
}
