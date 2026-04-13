package receiver

import (
	"fmt"

	"go.opentelemetry.io/collector/pdata/pcommon"
	"go.opentelemetry.io/collector/pdata/ptrace"
)

// extractFromPdata walks the pdata Traces structure and returns flat span maps
// in OTLP-JSON-compatible form (status as object, hex ids).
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
				parentStr := ""
				if !s.ParentSpanID().IsEmpty() {
					parentStr = s.ParentSpanID().String()
				}
				span := map[string]interface{}{
					"traceId":           s.TraceID().String(),
					"spanId":            s.SpanID().String(),
					"parentSpanId":      parentStr,
					"name":              s.Name(),
					"startTimeUnixNano": int64(s.StartTimestamp()),
					"endTimeUnixNano":   int64(s.EndTimestamp()),
					"status": map[string]interface{}{
						"code": int(s.Status().Code()),
					},
				}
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
