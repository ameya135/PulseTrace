package tests

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/pulsetrace/collector/internal/publisher"
	"github.com/pulsetrace/collector/internal/receiver"
)

func TestHTTPReceiverAcceptsValidOTLP(t *testing.T) {
	mockPub := publisher.NewMockPublisher()
	recv := receiver.NewHTTPReceiver(mockPub, 100*time.Millisecond, 500)

	payload := map[string]interface{}{
		"resourceSpans": []map[string]interface{}{
			{
				"scopeSpans": []map[string]interface{}{
					{
						"spans": []map[string]interface{}{
							{
								"traceId":           "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
								"spanId":            "bbbbbbbbbbbbbbbb",
								"name":              "planner.llm_call",
								"startTimeUnixNano": 1700000000000000000,
							},
						},
					},
				},
			},
		},
	}
	body, _ := json.Marshal(payload)
	req := httptest.NewRequest(http.MethodPost, "/v1/traces", bytes.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()

	recv.HandleHTTP(w, req)

	if w.Code != http.StatusOK {
		t.Errorf("expected 200 got %d", w.Code)
	}

	time.Sleep(200 * time.Millisecond) // wait for batch window
	if mockPub.PublishCount() == 0 {
		t.Error("expected at least one publish call")
	}
}

func TestHTTPReceiverDropsMalformedSpan(t *testing.T) {
	mockPub := publisher.NewMockPublisher()
	recv := receiver.NewHTTPReceiver(mockPub, 100*time.Millisecond, 500)

	payload := map[string]interface{}{"not": "otlp"}
	body, _ := json.Marshal(payload)
	req := httptest.NewRequest(http.MethodPost, "/v1/traces", bytes.NewReader(body))
	w := httptest.NewRecorder()

	recv.HandleHTTP(w, req)
	time.Sleep(200 * time.Millisecond)

	if mockPub.PublishCount() != 0 {
		t.Error("malformed payload should not produce publish calls")
	}
}
