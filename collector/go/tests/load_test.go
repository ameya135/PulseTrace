package tests

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"net/http/httptest"
	"testing"
	"time"

	"go.opentelemetry.io/collector/pdata/pcommon"
	"go.opentelemetry.io/collector/pdata/ptrace"
	"go.opentelemetry.io/collector/pdata/ptrace/ptraceotlp"

	"github.com/pulsetrace/collector/internal/publisher"
	"github.com/pulsetrace/collector/internal/receiver"
)

func mustTraceID(h string) pcommon.TraceID {
	var tid pcommon.TraceID
	_, err := hex.Decode(tid[:], []byte(h))
	if err != nil {
		panic(err)
	}
	return tid
}

func mustSpanID(h string) pcommon.SpanID {
	var sid pcommon.SpanID
	_, err := hex.Decode(sid[:], []byte(h))
	if err != nil {
		panic(err)
	}
	return sid
}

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

func BenchmarkCollectorProtobufThroughput(b *testing.B) {
	mockPub := publisher.NewMockPublisher()
	recv := receiver.NewHTTPReceiver(mockPub, 10*time.Millisecond, 5000)

	td := ptrace.NewTraces()
	rs := td.ResourceSpans().AppendEmpty()
	ss := rs.ScopeSpans().AppendEmpty()
	sp := ss.Spans().AppendEmpty()
	sp.SetTraceID(mustTraceID("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))
	sp.SetSpanID(mustSpanID("bbbbbbbbbbbbbbbb"))
	sp.SetName("bench.proto")

	req := ptraceotlp.NewExportRequestFromTraces(td)
	body, err := req.MarshalProto()
	if err != nil {
		b.Fatal(err)
	}

	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		req := httptest.NewRequest("POST", "/v1/traces", bytes.NewReader(body))
		req.Header.Set("Content-Type", "application/x-protobuf")
		w := httptest.NewRecorder()
		recv.HandleHTTP(w, req)
	}
}

func BenchmarkCollectorJSONPdataThroughput(b *testing.B) {
	mockPub := publisher.NewMockPublisher()
	recv := receiver.NewHTTPReceiver(mockPub, 10*time.Millisecond, 5000)

	td := ptrace.NewTraces()
	rs := td.ResourceSpans().AppendEmpty()
	ss := rs.ScopeSpans().AppendEmpty()
	sp := ss.Spans().AppendEmpty()
	sp.SetTraceID(mustTraceID("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))
	sp.SetSpanID(mustSpanID("bbbbbbbbbbbbbbbb"))
	sp.SetName("bench.json_pdata")

	exp := ptraceotlp.NewExportRequestFromTraces(td)
	body, err := exp.MarshalJSON()
	if err != nil {
		b.Fatal(err)
	}

	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		req := httptest.NewRequest("POST", "/v1/traces", bytes.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		recv.HandleHTTP(w, req)
	}
}
