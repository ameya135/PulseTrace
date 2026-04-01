package tests

import (
	"context"
	"testing"

	"github.com/pulsetrace/collector/internal/publisher"
)

func TestMockPublisherRecordsPublish(t *testing.T) {
	mock := publisher.NewMockPublisher()
	spans := []map[string]interface{}{
		{"traceId": "abc", "spanId": "def", "name": "test.span"},
	}
	err := mock.Publish(context.Background(), spans)
	if err != nil {
		t.Errorf("unexpected error: %v", err)
	}
	if mock.PublishCount() != 1 {
		t.Errorf("expected 1 publish, got %d", mock.PublishCount())
	}
}
