package receiver

import (
	"fmt"
	"log"
)

// ExtractResult holds spans accepted from an OTLP JSON payload plus drop statistics.
type ExtractResult struct {
	Spans    []map[string]interface{}
	Accepted int
	Dropped  int
	Reasons  map[string]int
}

func traceHint(span map[string]interface{}) string {
	if v, ok := span["traceId"]; ok {
		return fmt.Sprint(v)
	}
	return ""
}

func extractSpans(payload map[string]interface{}) ExtractResult {
	out := ExtractResult{Reasons: make(map[string]int)}
	recordDrop := func(reason string, hint string) {
		out.Dropped++
		out.Reasons[reason]++
		incSpanDropped(reason)
		if hint != "" {
			log.Printf("WARN dropping span reason=%s traceId=%s", reason, hint)
		} else {
			log.Printf("WARN dropping span reason=%s", reason)
		}
	}

	resourceSpans, ok := payload["resourceSpans"].([]interface{})
	if !ok {
		recordDrop("invalid_resourceSpans_type", "")
		return out
	}
	for _, rs := range resourceSpans {
		rsMap, ok := rs.(map[string]interface{})
		if !ok {
			recordDrop("resourceSpan_not_object", "")
			continue
		}
		scopeSpans, ok := rsMap["scopeSpans"].([]interface{})
		if !ok {
			recordDrop("invalid_scopeSpans_type", "")
			continue
		}
		for _, ss := range scopeSpans {
			ssMap, ok := ss.(map[string]interface{})
			if !ok {
				recordDrop("scopeSpan_not_object", "")
				continue
			}
			rawSpans, ok := ssMap["spans"].([]interface{})
			if !ok {
				recordDrop("invalid_spans_array_type", "")
				continue
			}
			for _, s := range rawSpans {
				span, ok := s.(map[string]interface{})
				if !ok {
					recordDrop("span_not_object", "")
					continue
				}
				hint := traceHint(span)
				if _, ok := span["traceId"]; !ok {
					recordDrop("missing_traceId", "")
					continue
				}
				if _, ok := span["spanId"]; !ok {
					recordDrop("missing_spanId", hint)
					continue
				}
				if _, ok := span["name"]; !ok {
					recordDrop("missing_name", hint)
					continue
				}
				out.Spans = append(out.Spans, span)
				out.Accepted++
			}
		}
	}
	return out
}

// filterAcceptedSpans applies the same validation as extractSpans to an existing flat span list
// (e.g. from pdata) and records drops / metrics.
func filterAcceptedSpans(spans []map[string]interface{}) ExtractResult {
	out := ExtractResult{Reasons: make(map[string]int)}
	recordDrop := func(reason string, hint string) {
		out.Dropped++
		out.Reasons[reason]++
		incSpanDropped(reason)
		if hint != "" {
			log.Printf("WARN dropping span reason=%s traceId=%s", reason, hint)
		} else {
			log.Printf("WARN dropping span reason=%s", reason)
		}
	}
	for _, span := range spans {
		hint := traceHint(span)
		if _, ok := span["traceId"]; !ok {
			recordDrop("missing_traceId", "")
			continue
		}
		if _, ok := span["spanId"]; !ok {
			recordDrop("missing_spanId", hint)
			continue
		}
		if _, ok := span["name"]; !ok {
			recordDrop("missing_name", hint)
			continue
		}
		out.Spans = append(out.Spans, span)
		out.Accepted++
	}
	return out
}
