use std::net::SocketAddr;
use std::sync::Arc;

use anyhow::Result;
use axum::body::Bytes;
use axum::http::header::CONTENT_TYPE;
use axum::http::StatusCode;
use axum::routing::{get, post};
use axum::Json;
use axum::Router;
use prost::Message;
use serde_json::{json, Map, Value};
use tower_http::limit::RequestBodyLimitLayer;

use crate::otlp_convert::pdata_span_to_json;
use crate::pb::opentelemetry::proto::collector::trace::v1::ExportTraceServiceRequest;
use crate::processor::Batcher;

const DEFAULT_MAX_BODY: usize = 10 * 1024 * 1024;

fn max_body_bytes() -> usize {
    std::env::var("PULSETRACE_MAX_BODY_BYTES")
        .ok()
        .and_then(|s| s.parse().ok())
        .filter(|&n| n > 0)
        .unwrap_or(DEFAULT_MAX_BODY)
}

pub async fn serve(addr: SocketAddr, batcher: Arc<Batcher>) -> Result<()> {
    let b = Arc::clone(&batcher);
    let app = Router::new()
        .route("/health", get(health))
        .route("/metrics", get(metrics))
        .route(
            "/v1/traces",
            post(move |headers: axum::http::HeaderMap, body: Bytes| {
                let b = Arc::clone(&b);
                async move { traces_handler(b, headers, body).await }
            }),
        )
        .layer(RequestBodyLimitLayer::new(max_body_bytes()));

    let listener = tokio::net::TcpListener::bind(addr).await?;
    axum::serve(listener, app).await?;
    Ok(())
}

async fn health() -> Json<Value> {
    Json(json!({"status":"ok","service":"collector-rust"}))
}

async fn metrics() -> &'static str {
    "# collector rust — wire prometheus registry as needed\n"
}

async fn traces_handler(
    batcher: Arc<Batcher>,
    headers: axum::http::HeaderMap,
    body: Bytes,
) -> Result<Json<Value>, StatusCode> {
    let ct = headers
        .get(CONTENT_TYPE)
        .and_then(|v| v.to_str().ok())
        .unwrap_or("")
        .to_lowercase();

    let spans: Vec<Value> = if ct.contains("protobuf") || ct.contains("x-protobuf") {
        extract_spans_proto(&body)?
    } else {
        let v: Value = serde_json::from_slice(&body).map_err(|_| StatusCode::BAD_REQUEST)?;
        extract_spans_http(&v)
    };

    let mut accepted: u64 = 0;
    for span in spans {
        batcher
            .add(span)
            .await
            .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
        accepted += 1;
    }

    Ok(Json(json!({
        "accepted": accepted,
        "dropped": 0,
        "reasons": Map::new(),
    })))
}

fn extract_spans_proto(body: &[u8]) -> Result<Vec<Value>, StatusCode> {
    let req = ExportTraceServiceRequest::decode(body).map_err(|_| StatusCode::BAD_REQUEST)?;
    let mut out = Vec::new();
    for rss in req.resource_spans {
        for ss in rss.scope_spans {
            for s in ss.spans {
                let v = pdata_span_to_json(&s).map_err(|_| StatusCode::BAD_REQUEST)?;
                out.push(v);
            }
        }
    }
    Ok(out)
}

fn extract_spans_http(payload: &Value) -> Vec<Value> {
    let mut out = Vec::new();
    let Some(rs) = payload.get("resourceSpans").and_then(|x| x.as_array()) else {
        return out;
    };
    for rs_item in rs {
        let Some(ss) = rs_item.get("scopeSpans").and_then(|x| x.as_array()) else {
            continue;
        };
        for scope in ss {
            let Some(spans) = scope.get("spans").and_then(|x| x.as_array()) else {
                continue;
            };
            for sp in spans {
                if sp.get("traceId").is_none()
                    || sp.get("spanId").is_none()
                    || sp.get("name").is_none()
                {
                    continue;
                }
                out.push(sp.clone());
            }
        }
    }
    out
}
