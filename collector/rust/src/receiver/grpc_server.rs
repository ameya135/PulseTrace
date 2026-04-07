use std::net::SocketAddr;
use std::sync::Arc;

use anyhow::Result;
use serde_json::{json, Value};
use tonic::transport::Server;
use tonic::{Request, Response, Status};

use crate::pb::opentelemetry::proto::collector::trace::v1::trace_service_server::{
    TraceService, TraceServiceServer,
};
use crate::pb::opentelemetry::proto::collector::trace::v1::{
    ExportTraceServiceRequest, ExportTraceServiceResponse,
};
use crate::pb::opentelemetry::proto::trace::v1::Span;

use crate::processor::Batcher;

pub struct GrpcTraceSvc {
    batcher: Arc<Batcher>,
}

#[tonic::async_trait]
impl TraceService for GrpcTraceSvc {
    async fn export(
        &self,
        req: Request<ExportTraceServiceRequest>,
    ) -> Result<Response<ExportTraceServiceResponse>, Status> {
        let inner = req.into_inner();
        for rss in inner.resource_spans {
            for ss in rss.scope_spans {
                for s in ss.spans {
                    let span = pdata_span_to_json(&s)?;
                    self.batcher
                        .add(span)
                        .await
                        .map_err(|e| Status::internal(e.to_string()))?;
                }
            }
        }
        Ok(Response::new(ExportTraceServiceResponse { partial_success: None }))
    }
}

fn pdata_span_to_json(s: &Span) -> Result<Value, Status> {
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
        "status": status_code,
        "attributes": attrs,
    }))
}

pub async fn serve(addr: SocketAddr, batcher: Arc<Batcher>) -> Result<()> {
    let svc = GrpcTraceSvc { batcher };
    let server = TraceServiceServer::new(svc);
    Server::builder().add_service(server).serve(addr).await?;
    Ok(())
}
