package plugin

import (
	"context"
	"log"
	"strings"
)

type noopProcessor struct{}

func (noopProcessor) Name() string { return "noop" }

func (noopProcessor) OnSpan(_ context.Context, _ *Span) error { return nil }

// Registry maps processor names from config/env to constructors.
type Registry struct {
	factories map[string]func() SpanProcessor
}

// NewRegistry returns the default registry with built-in processors.
func NewRegistry() *Registry {
	return &Registry{
		factories: map[string]func() SpanProcessor{
			"noop": func() SpanProcessor { return noopProcessor{} },
		},
	}
}

// Instantiate builds processors from comma-separated logical names.
func (r *Registry) Instantiate(names []string) []SpanProcessor {
	var out []SpanProcessor
	for _, n := range names {
		n = strings.TrimSpace(n)
		if n == "" {
			continue
		}
		f, ok := r.factories[n]
		if !ok {
			log.Printf("WARN unknown PULSETRACE_SPAN_PROCESSORS entry %q (skipped)", n)
			continue
		}
		out = append(out, f())
	}
	return out
}
