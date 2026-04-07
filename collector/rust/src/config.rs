use std::env;

use anyhow::{bail, Result};

#[derive(Debug, Clone)]
pub struct Config {
    pub http_port: u16,
    pub grpc_port: u16,
    pub redis_addr: String,
    pub batch_window_ms: u64,
    pub batch_max_spans: usize,
}

impl Config {
    pub fn from_env() -> Result<Self> {
        let http_port: u16 = env::var("PULSETRACE_HTTP_PORT")
            .ok()
            .and_then(|s| s.parse().ok())
            .unwrap_or(4318);
        let grpc_port: u16 = env::var("PULSETRACE_GRPC_PORT")
            .ok()
            .and_then(|s| s.parse().ok())
            .unwrap_or(4317);

        let redis_addr = resolve_redis()?;

        Ok(Self {
            http_port,
            grpc_port,
            redis_addr,
            batch_window_ms: 100,
            batch_max_spans: 500,
        })
    }
}

fn resolve_redis() -> Result<String> {
    if let Ok(url) = env::var("PULSETRACE_REDIS_URL") {
        if let Some(host) = redis_host_from_url(&url) {
            return Ok(host);
        }
    }
    if let Ok(addr) = env::var("PULSETRACE_REDIS_ADDR") {
        if !addr.is_empty() {
            return Ok(addr);
        }
    }
    Ok("127.0.0.1:6379".into())
}

fn redis_host_from_url(raw: &str) -> Option<String> {
    let rest = raw.strip_prefix("redis://").or_else(|| raw.strip_prefix("rediss://"))?;
    let hostport = rest.split('/').next()?.split('@').last()?;
    Some(hostport.to_string())
}
