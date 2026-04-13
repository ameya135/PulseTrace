package receiver

import (
	"bytes"
	"encoding/json"
	"io"
	"log"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"

	"go.opentelemetry.io/collector/pdata/ptrace/ptraceotlp"

	"github.com/pulsetrace/collector/internal/processor"
)

// HTTPReceiver accepts OTLP HTTP spans on /v1/traces (JSON or protobuf).
type HTTPReceiver struct {
	batcher processor.SpanAdder
}

// NewHTTPReceiver builds a single mutex-backed batcher (legacy / tests).
func NewHTTPReceiver(pub processor.Publisher, window time.Duration, maxSize int) *HTTPReceiver {
	return &HTTPReceiver{
		batcher: processor.NewBatcher(pub, window, maxSize),
	}
}

// NewHTTPReceiverWithBatcher uses a shared batching sink (e.g. sharded batchers).
func NewHTTPReceiverWithBatcher(batcher processor.SpanAdder) *HTTPReceiver {
	return &HTTPReceiver{batcher: batcher}
}

func maxBodyBytes() int64 {
	const defaultMax = 10 * 1024 * 1024
	s := strings.TrimSpace(os.Getenv("PULSETRACE_MAX_BODY_BYTES"))
	if s == "" {
		return defaultMax
	}
	n, err := strconv.ParseInt(s, 10, 64)
	if err != nil || n <= 0 {
		return defaultMax
	}
	return n
}

func (r *HTTPReceiver) HandleHTTP(w http.ResponseWriter, req *http.Request) {
	start := time.Now()
	codec := "json"
	defer func() {
		observeIngest(codec, time.Since(start).Seconds())
	}()

	maxB := maxBodyBytes()
	body, err := io.ReadAll(http.MaxBytesReader(w, req.Body, maxB))
	if err != nil {
		http.Error(w, "request body too large or bad request", http.StatusBadRequest)
		return
	}
	defer func() { _ = req.Body.Close() }()

	ct := strings.ToLower(req.Header.Get("Content-Type"))
	var res ExtractResult

	switch {
	case strings.Contains(ct, "application/x-protobuf"),
		strings.Contains(ct, "application/protobuf"):
		codec = "protobuf"
		exp := ptraceotlp.NewExportRequest()
		if err := exp.UnmarshalProto(body); err != nil {
			http.Error(w, "invalid OTLP protobuf", http.StatusBadRequest)
			return
		}
		res = filterAcceptedSpans(extractFromPdata(exp.Traces()))
	default:
		exp := ptraceotlp.NewExportRequest()
		if err := exp.UnmarshalJSON(body); err == nil {
			codec = "json_pdata"
			res = filterAcceptedSpans(extractFromPdata(exp.Traces()))
			// Non-OTLP JSON often unmarshals as an empty request; fall back to map walk for drop reasons.
			if res.Accepted == 0 && res.Dropped == 0 {
				var payload map[string]interface{}
				if err := json.Unmarshal(body, &payload); err == nil {
					mapRes := extractSpans(payload)
					if mapRes.Accepted > 0 || mapRes.Dropped > 0 {
						codec = "json_map"
						res = mapRes
					}
				}
			}
		} else {
			codec = "json_map"
			var payload map[string]interface{}
			dec := json.NewDecoder(bytes.NewReader(body))
			if err := dec.Decode(&payload); err != nil {
				http.Error(w, "invalid JSON", http.StatusBadRequest)
				return
			}
			res = extractSpans(payload)
		}
	}

	for _, span := range res.Spans {
		r.batcher.Add(span)
	}

	w.Header().Set("Content-Type", "application/json")
	resp := map[string]interface{}{
		"accepted": res.Accepted,
		"dropped":  res.Dropped,
		"reasons":  res.Reasons,
	}
	if err := json.NewEncoder(w).Encode(resp); err != nil {
		log.Printf("WARN failed to write /v1/traces response: %v", err)
	}
}
