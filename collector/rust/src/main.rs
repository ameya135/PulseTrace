//! PulseTrace collector (Rust) — OTLP HTTP + gRPC ingestion with Redis Streams parity to `collector/go`.

mod config;
mod otlp_convert;
mod pb;
mod processor;
mod publisher;
mod receiver;

use std::net::SocketAddr;
use std::sync::Arc;

use anyhow::Result;
use tracing_subscriber::EnvFilter;

use crate::config::Config;
use crate::processor::Batcher;
use crate::publisher::RedisPublisher;
use crate::receiver::{grpc_server, http_server};

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(EnvFilter::from_default_env())
        .init();

    let cfg = Config::from_env()?;
    let redis = Arc::new(RedisPublisher::connect(&cfg.redis_addr).await?);

    let http_batch = Arc::new(Batcher::new(
        Arc::clone(&redis),
        cfg.batch_window_ms,
        cfg.batch_max_spans,
    ));
    let grpc_batch = Arc::new(Batcher::new(
        Arc::clone(&redis),
        cfg.batch_window_ms,
        cfg.batch_max_spans,
    ));

    tokio::spawn(Arc::clone(&http_batch).flush_loop());
    tokio::spawn(Arc::clone(&grpc_batch).flush_loop());

    let http_addr: SocketAddr = format!("0.0.0.0:{}", cfg.http_port).parse()?;
    let grpc_addr: SocketAddr = format!("0.0.0.0:{}", cfg.grpc_port).parse()?;

    let h1 = tokio::spawn(http_server::serve(http_addr, Arc::clone(&http_batch)));
    let h2 = tokio::spawn(grpc_server::serve(grpc_addr, Arc::clone(&grpc_batch)));

    tracing::info!(
        http = %http_addr,
        grpc = %grpc_addr,
        redis = %cfg.redis_addr,
        "pulsetrace-collector-rust started"
    );

    tokio::select! {
        r = h1 => { r??; }
        r = h2 => { r??; }
    }
    Ok(())
}
