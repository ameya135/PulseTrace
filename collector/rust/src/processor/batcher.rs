use std::sync::Arc;
use std::time::Duration;

use anyhow::Result;
use serde_json::Value;
use tokio::sync::Mutex;

use crate::publisher::RedisPublisher;

pub struct Batcher {
    redis: Arc<RedisPublisher>,
    window: Duration,
    max_size: usize,
    pending: Mutex<Vec<Value>>,
}

impl Batcher {
    pub fn new(redis: Arc<RedisPublisher>, window_ms: u64, max_size: usize) -> Self {
        Self {
            redis,
            window: Duration::from_millis(window_ms),
            max_size,
            pending: Mutex::new(Vec::with_capacity(max_size)),
        }
    }

    pub async fn flush_loop(self: Arc<Self>) {
        let mut tick = tokio::time::interval(self.window);
        loop {
            tick.tick().await;
            let batch: Vec<Value> = {
                let mut g = self.pending.lock().await;
                if g.is_empty() {
                    continue;
                }
                std::mem::take(&mut *g)
            };
            if let Err(e) = self.redis.publish(batch).await {
                tracing::error!("redis publish: {e}");
            }
        }
    }

    pub async fn add(&self, span: Value) -> Result<()> {
        let mut g = self.pending.lock().await;
        g.push(span);
        if g.len() >= self.max_size {
            let batch = std::mem::take(&mut *g);
            drop(g);
            self.redis.publish(batch).await?;
        }
        Ok(())
    }
}
