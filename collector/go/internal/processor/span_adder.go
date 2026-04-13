package processor

// SpanAdder receives individual span maps (HTTP and gRPC paths).
type SpanAdder interface {
	Add(span map[string]interface{})
}
