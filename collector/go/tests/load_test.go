package tests

import (
	"bytes"
	"encoding/json"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/pulsetrace/collector/internal/publisher"
	"github.com/pulsetrace/collector/internal/receiver"
)

func BenchmarkCollectorThroughput(b *testing.B) {
	mockPub := publisher.NewMockPublisher()
	recv := receiver.NewHTTPReceiver(mockPub, 10*time.Millisecond, 5000)

	payload := map[string]interface{}{
		"resourceSpans": []map[string]interface{}{
			{
				"scopeSpans": []map[string]interface{}{
					{
						"spans": []map[string]interface{}{
							{
								"traceId": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
								"spanId":  "bbbbbbbbbbbbbbbb",
								"name":    "bench.span",
							},
						},
					},
				},
			},
		},
	}
	body, _ := json.Marshal(payload)

	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		req := httptest.NewRequest("POST", "/v1/traces", bytes.NewReader(body))
		w := httptest.NewRecorder()
		recv.HandleHTTP(w, req)
	}
}
