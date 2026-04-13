use std::net::SocketAddr;
use std::sync::Arc;

use anyhow::Result;
use tonic::transport::Server;
use tonic::{Request, Response, Status};

use crate::pb::opentelemetry::proto::collector::trace::v1::trace_service_server::{
    TraceService, TraceServiceServer,
};
use crate::pb::opentelemetry::proto::collector::trace::v1::{
    ExportTraceServiceRequest, ExportTraceServiceResponse,
};

use crate::otlp_convert::pdata_span_to_json;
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

pub async fn serve(addr: SocketAddr, batcher: Arc<Batcher>) -> Result<()> {
    let svc = GrpcTraceSvc { batcher };
    let server = TraceServiceServer::new(svc);
    Server::builder().add_service(server).serve(addr).await?;
    Ok(())
}
