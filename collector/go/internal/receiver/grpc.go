package receiver

import (
	"context"
	"fmt"
	"log"
	"net"
	"time"

	"go.opentelemetry.io/collector/pdata/ptrace/ptraceotlp"
	"google.golang.org/grpc"

	"github.com/pulsetrace/collector/internal/processor"
)

// GRPCReceiver accepts OTLP gRPC spans.
type GRPCReceiver struct {
	ptraceotlp.UnimplementedGRPCServer
	batcher processor.SpanAdder
}

func NewGRPCReceiver(pub processor.Publisher, window time.Duration, maxSize int) *GRPCReceiver {
	return NewGRPCReceiverWithBatcher(processor.NewBatcher(pub, window, maxSize))
}

func NewGRPCReceiverWithBatcher(batcher processor.SpanAdder) *GRPCReceiver {
	return &GRPCReceiver{
		batcher: batcher,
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

// ServeGRPC starts a gRPC server with its own batcher (legacy).
func ServeGRPC(pub processor.Publisher, port int) (*grpc.Server, error) {
	b := processor.NewBatcher(pub, 100*time.Millisecond, 500)
	return ServeGRPCWithBatcher(b, port)
}

// ServeGRPCWithBatcher uses a shared SpanAdder (same sharded pipeline as HTTP).
func ServeGRPCWithBatcher(batcher processor.SpanAdder, port int) (*grpc.Server, error) {
	lis, err := net.Listen("tcp", fmt.Sprintf(":%d", port))
	if err != nil {
		return nil, err
	}
	srv := grpc.NewServer()
	recv := NewGRPCReceiverWithBatcher(batcher)
	ptraceotlp.RegisterGRPCServer(srv, recv)
	go func() {
		if err := srv.Serve(lis); err != nil {
			log.Printf("gRPC server error: %v", err)
		}
	}()
	return srv, nil
}
