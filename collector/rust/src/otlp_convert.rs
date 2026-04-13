//! OTLP protobuf Span → JSON Value (Redis / analyzer parity with collector-go).

use serde_json::{json, Value};
use tonic::Status;

use crate::pb::opentelemetry::proto::trace::v1::Span;

pub fn pdata_span_to_json(s: &Span) -> Result<Value, Status> {
    let trace_id = hex::encode(&s.trace_id);
    let span_id = hex::encode(&s.span_id);
    let parent = if s.parent_span_id.is_empty() {
        String::new()
    } else {
        hex::encode(&s.parent_span_id)
    };
    let mut attrs: Vec<Value> = Vec::new();
    for kv in &s.attributes {
        let val_str = kv
            .value
            .as_ref()
            .map(|av| format!("{:?}", av))
            .unwrap_or_default();
        attrs.push(json!({
            "key": kv.key,
            "value": { "stringValue": val_str }
        }));
    }
    let status_code = s
        .status
        .as_ref()
        .map(|st| st.code as i32)
        .unwrap_or(0);
    Ok(json!({
        "traceId": trace_id,
        "spanId": span_id,
        "parentSpanId": parent,
        "name": s.name,
        "startTimeUnixNano": s.start_time_unix_nano as i64,
        "endTimeUnixNano": s.end_time_unix_nano as i64,
        "status": { "code": status_code },
        "attributes": attrs,
    }))
}
