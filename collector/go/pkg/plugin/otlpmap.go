package plugin

import (
	"context"
	"fmt"
)

// SpanFromOTLPMap builds a plugin Span view from the collector's OTLP JSON-like map.
func SpanFromOTLPMap(m map[string]interface{}) *Span {
	s := &Span{Attributes: map[string]interface{}{}}
	if v, ok := m["traceId"].(string); ok {
		s.TraceID = v
	}
	if v, ok := m["spanId"].(string); ok {
		s.SpanID = v
	}
	if v, ok := m["parentSpanId"].(string); ok {
		s.ParentSpanID = v
	}
	if v, ok := m["name"].(string); ok {
		s.Name = v
	}
	if v, ok := m["startTimeUnixNano"].(int64); ok {
		s.StartTimeNano = v
	} else if v, ok := m["startTimeUnixNano"].(float64); ok {
		s.StartTimeNano = int64(v)
	}
	if v, ok := m["endTimeUnixNano"].(int64); ok {
		s.EndTimeNano = v
	} else if v, ok := m["endTimeUnixNano"].(float64); ok {
		s.EndTimeNano = int64(v)
	}
	if st, ok := m["status"].(map[string]interface{}); ok {
		if c, ok := st["code"].(float64); ok {
			s.Status = int(c)
		} else if c, ok := st["code"].(int); ok {
			s.Status = c
		}
	}
	if attrs, ok := m["attributes"].([]interface{}); ok {
		for _, a := range attrs {
			am, ok := a.(map[string]interface{})
			if !ok {
				continue
			}
			key, _ := am["key"].(string)
			vm, _ := am["value"].(map[string]interface{})
			if key == "" || vm == nil {
				continue
			}
			if sv, ok := vm["stringValue"].(string); ok {
				s.Attributes[key] = sv
			} else {
				s.Attributes[key] = fmt.Sprintf("%v", vm)
			}
		}
	}
	return s
}

// ApplySpanProcessors runs processors; returns error if a processor fails (span dropped).
func ApplySpanProcessors(ctx context.Context, procs []SpanProcessor, spanMap map[string]interface{}) error {
	if len(procs) == 0 {
		return nil
	}
	ps := SpanFromOTLPMap(spanMap)
	for _, p := range procs {
		if err := p.OnSpan(ctx, ps); err != nil {
			return fmt.Errorf("processor %s: %w", p.Name(), err)
		}
	}
	return nil
}
