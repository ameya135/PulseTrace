package receiver

import (
	"context"
	"fmt"
	"log"
	"net"
	"time"

	"go.opentelemetry.io/collector/pdata/pcommon"
	"go.opentelemetry.io/collector/pdata/ptrace"
	"go.opentelemetry.io/collector/pdata/ptrace/ptraceotlp"
	"google.golang.org/grpc"

	"github.com/pulsetrace/collector/internal/processor"
)

// GRPCReceiver accepts OTLP gRPC spans.
type GRPCReceiver struct {
	ptraceotlp.UnimplementedGRPCServer
	batcher *processor.Batcher
}

func NewGRPCReceiver(pub processor.Publisher, window time.Duration, maxSize int) *GRPCReceiver {
	return &GRPCReceiver{
		batcher: processor.NewBatcher(pub, window, maxSize),
	}
}

func (r *GRPCReceiver) Export(
	ctx context.Context,
	req ptraceotlp.ExportRequest,
) (ptraceotlp.ExportResponse, error) {
	spans := extractFromPdata(req.Traces())
	for _, span := range spans {
		r.batcher.Add(span)
	}
	return ptraceotlp.NewExportResponse(), nil
}

// extractFromPdata walks the pdata Traces structure and returns flat span maps.
func extractFromPdata(traces ptrace.Traces) []map[string]interface{} {
	var spans []map[string]interface{}
	rss := traces.ResourceSpans()
	for i := 0; i < rss.Len(); i++ {
		rs := rss.At(i)
		sss := rs.ScopeSpans()
		for j := 0; j < sss.Len(); j++ {
			ss := sss.At(j)
			for k := 0; k < ss.Spans().Len(); k++ {
				s := ss.Spans().At(k)
				span := map[string]interface{}{
					"traceId":           s.TraceID().String(),
					"spanId":            s.SpanID().String(),
					"parentSpanId":      s.ParentSpanID().String(),
					"name":              s.Name(),
					"startTimeUnixNano": int64(s.StartTimestamp()),
					"endTimeUnixNano":   int64(s.EndTimestamp()),
					"status":            int(s.Status().Code()),
				}
				// Extract attributes using pcommon.Map.Range
				attrs := make([]map[string]interface{}, 0, s.Attributes().Len())
				s.Attributes().Range(func(attrKey string, attrVal pcommon.Value) bool {
					attrs = append(attrs, map[string]interface{}{
						"key":   attrKey,
						"value": map[string]interface{}{"stringValue": fmt.Sprintf("%v", attrVal.AsRaw())},
					})
					return true
				})
				span["attributes"] = attrs
				spans = append(spans, span)
			}
		}
	}
	return spans
}

// ServeGRPC starts a gRPC server and returns it.
func ServeGRPC(pub processor.Publisher, port int) (*grpc.Server, error) {
	lis, err := net.Listen("tcp", fmt.Sprintf(":%d", port))
	if err != nil {
		return nil, err
	}
	srv := grpc.NewServer()
	recv := NewGRPCReceiver(pub, 100*time.Millisecond, 500)
	ptraceotlp.RegisterGRPCServer(srv, recv)
	go func() {
		if err := srv.Serve(lis); err != nil {
			log.Printf("gRPC server error: %v", err)
		}
	}()
	return srv, nil
}
