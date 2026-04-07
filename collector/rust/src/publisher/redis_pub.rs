//! Redis Streams publisher — parity with `collector/go/internal/publisher/redis.go`.

use anyhow::Result;
use redis::aio::ConnectionManager;
use redis::AsyncCommands;
use serde_json::{json, Value};

const STREAM_SPANS: &str = "pt:stream:spans";
const STREAM_EVENTS: &str = "pt:stream:events";
const STREAM_MAX_LEN: i64 = 100_000;

#[derive(Clone)]
pub struct RedisPublisher {
    con: ConnectionManager,
}

impl RedisPublisher {
    pub async fn connect(addr: &str) -> Result<Self> {
        let client = redis::Client::open(format!("redis://{addr}/"))?;
        let con = ConnectionManager::new(client).await?;
        Ok(Self { con })
    }

    pub async fn publish(&self, spans: Vec<Value>) -> Result<()> {
        let mut con = self.con.clone();
        for mut span in spans {
            enrich_operation_type(&mut span);
            let data = serde_json::to_string(&span)?;
            let _: String = redis::cmd("XADD")
                .arg(STREAM_SPANS)
                .arg("MAXLEN")
                .arg("~")
                .arg(STREAM_MAX_LEN)
                .arg("*")
                .arg("data")
                .arg(&data)
                .query_async(&mut con)
                .await?;

            if let Some(op) = span.get("operationType").and_then(|v| v.as_str()) {
                if event_op(op) {
                    let event = event_json(&span);
                    let edata = serde_json::to_string(&event)?;
                    let _: String = redis::cmd("XADD")
                        .arg(STREAM_EVENTS)
                        .arg("MAXLEN")
                        .arg("~")
                        .arg(STREAM_MAX_LEN)
                        .arg("*")
                        .arg("data")
                        .arg(&edata)
                        .query_async(&mut con)
                        .await?;
                }
            }
        }
        Ok(())
    }
}

fn event_op(op: &str) -> bool {
    matches!(
        op,
        "tool_call" | "handoff" | "message_send" | "message_receive" | "state_update"
    )
}

fn event_json(span: &Value) -> Value {
    let event_type = get_attr(span, "pt.operation.type")
        .or_else(|| span.get("operationType").cloned())
        .unwrap_or(Value::Null);
    json!({
        "span_id": span.get("spanId"),
        "trace_id": span.get("traceId"),
        "session_id": get_attr(span, "pt.session.id"),
        "agent_id": get_attr(span, "pt.agent.id"),
        "event_type": event_type,
        "target_agent_id": get_attr(span, "pt.handoff.target"),
    })
}

fn get_attr(span: &Value, key: &str) -> Option<Value> {
    let attrs = span.get("attributes")?.as_array()?;
    for a in attrs {
        let o = a.as_object()?;
        if o.get("key")? == &json!(key) {
            return o.get("value")?.get("stringValue").cloned();
        }
    }
    None
}

fn enrich_operation_type(span: &mut Value) {
    let obj = match span.as_object_mut() {
        Some(o) => o,
        None => return,
    };
    if obj.contains_key("operationType") {
        return;
    }
    if let Some(s) = get_attr(span, "pt.operation.type").and_then(|v| v.as_str().map(String::from)) {
        obj.insert("operationType".into(), json!(s));
        return;
    }
    if let Some(s) = get_attr(span, "gen_ai.operation.name").and_then(|v| v.as_str().map(String::from)) {
        obj.insert("operationType".into(), json!(s));
    }
}
