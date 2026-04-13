package processor

import (
	"context"
	"log"

	"github.com/pulsetrace/collector/pkg/plugin"
)

// ProcessorChain runs optional SpanProcessor hooks before forwarding to inner.
type ProcessorChain struct {
	inner SpanAdder
	procs []plugin.SpanProcessor
}

// NewProcessorChain wraps a SpanAdder with zero or more processors.
func NewProcessorChain(inner SpanAdder, procs []plugin.SpanProcessor) *ProcessorChain {
	return &ProcessorChain{inner: inner, procs: procs}
}

// Add implements SpanAdder.
func (c *ProcessorChain) Add(span map[string]interface{}) {
	if err := plugin.ApplySpanProcessors(context.Background(), c.procs, span); err != nil {
		log.Printf("INFO span dropped by processor pipeline: %v", err)
		return
	}
	c.inner.Add(span)
}
