package config

import (
	"os"
	"strings"

	"github.com/pulsetrace/collector/pkg/plugin"
)

// LoadSpanProcessors reads PULSETRACE_SPAN_PROCESSORS (comma-separated names).
func LoadSpanProcessors() []plugin.SpanProcessor {
	raw := strings.TrimSpace(os.Getenv("PULSETRACE_SPAN_PROCESSORS"))
	if raw == "" {
		return nil
	}
	names := strings.Split(raw, ",")
	return plugin.NewRegistry().Instantiate(names)
}
