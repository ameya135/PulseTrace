use std::net::SocketAddr;
use std::sync::Arc;

use anyhow::Result;
use axum::body::Bytes;
use axum::http::StatusCode;
use axum::routing::{get, post};
use axum::Json;
use axum::Router;
use serde_json::{json, Value};

use crate::processor::Batcher;

pub async fn serve(addr: SocketAddr, batcher: Arc<Batcher>) -> Result<()> {
    let b = Arc::clone(&batcher);
    let app = Router::new()
        .route("/health", get(health))
        .route("/metrics", get(metrics))
        .route(
            "/v1/traces",
            post(move |body: Bytes| {
                let b = Arc::clone(&b);
                async move { traces_handler(b, body).await }
            }),
        );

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

async fn traces_handler(batcher: Arc<Batcher>, body: Bytes) -> Result<StatusCode, StatusCode> {
    let v: Value = serde_json::from_slice(&body).map_err(|_| StatusCode::BAD_REQUEST)?;
    let spans = extract_spans_http(&v);
    for span in spans {
        batcher.add(span).await.map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    }
    Ok(StatusCode::OK)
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
