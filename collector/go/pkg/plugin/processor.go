package plugin

import "context"

// Span is the internal representation passed to processors.
type Span struct {
	TraceID       string
	SpanID        string
	ParentSpanID  string
	Name          string
	StartTimeNano int64
	EndTimeNano   int64
	Attributes    map[string]interface{}
	Status        int // 0=unset, 1=ok, 2=error
}

// SpanProcessor is the plugin interface for custom span processing.
// All first-party processors implement this interface.
// Name() must return a unique identifier.
type SpanProcessor interface {
	OnSpan(ctx context.Context, span *Span) error
	Name() string
}
