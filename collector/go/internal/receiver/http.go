package receiver

import (
	"encoding/json"
	"io"
	"log"
	"net/http"
	"time"

	"github.com/pulsetrace/collector/internal/processor"
)

// HTTPReceiver accepts OTLP HTTP/JSON spans on /v1/traces.
type HTTPReceiver struct {
	batcher *processor.Batcher
}

func NewHTTPReceiver(pub processor.Publisher, window time.Duration, maxSize int) *HTTPReceiver {
	return &HTTPReceiver{
		batcher: processor.NewBatcher(pub, window, maxSize),
	}
}

func (r *HTTPReceiver) HandleHTTP(w http.ResponseWriter, req *http.Request) {
	body, err := io.ReadAll(req.Body)
	if err != nil {
		http.Error(w, "bad request", http.StatusBadRequest)
		return
	}
	defer func() { _ = req.Body.Close() }()

	var payload map[string]interface{}
	if err := json.Unmarshal(body, &payload); err != nil {
		http.Error(w, "invalid JSON", http.StatusBadRequest)
		return
	}

	spans := extractSpans(payload)
	for _, span := range spans {
		r.batcher.Add(span)
	}
	w.WriteHeader(http.StatusOK)
}

func extractSpans(payload map[string]interface{}) []map[string]interface{} {
	var spans []map[string]interface{}
	resourceSpans, ok := payload["resourceSpans"].([]interface{})
	if !ok {
		return spans
	}
	for _, rs := range resourceSpans {
		rsMap, ok := rs.(map[string]interface{})
		if !ok {
			continue
		}
		scopeSpans, ok := rsMap["scopeSpans"].([]interface{})
		if !ok {
			continue
		}
		for _, ss := range scopeSpans {
			ssMap, ok := ss.(map[string]interface{})
			if !ok {
				continue
			}
			rawSpans, ok := ssMap["spans"].([]interface{})
			if !ok {
				continue
			}
			for _, s := range rawSpans {
				span, ok := s.(map[string]interface{})
				if !ok {
					continue
				}
				// Require traceId, spanId, name
				if _, ok := span["traceId"]; !ok {
					log.Printf("dropping malformed span: missing traceId")
					continue
				}
				if _, ok := span["spanId"]; !ok {
					log.Printf("dropping malformed span: missing spanId")
					continue
				}
				if _, ok := span["name"]; !ok {
					log.Printf("dropping malformed span: missing name")
					continue
				}
				spans = append(spans, span)
			}
		}
	}
	return spans
}
