-- Executed on ClickHouse container first start (docker-entrypoint-initdb.d).
CREATE DATABASE IF NOT EXISTS pulsetrace;

CREATE TABLE IF NOT EXISTS pulsetrace.spans (
    span_id       UUID,
    trace_id      UUID,
    parent_span_id Nullable(UUID),
    session_id    UUID,
    agent_id      LowCardinality(String),
    agent_name    String CODEC(ZSTD(1)),
    agent_role    Nullable(String) CODEC(ZSTD(1)),
    framework     LowCardinality(String),
    operation_type LowCardinality(String),
    start_time    DateTime64(6),
    end_time      Nullable(DateTime64(6)),
    duration_ms   Nullable(Float64),
    input_tokens  Nullable(Int32),
    output_tokens Nullable(Int32),
    model         Nullable(String) CODEC(ZSTD(1)),
    cost_usd      Nullable(Float64),
    input_payload String CODEC(ZSTD(1)),
    output_payload String CODEC(ZSTD(1)),
    status        LowCardinality(String),
    error_message Nullable(String) CODEC(ZSTD(1)),
    otel_attributes String CODEC(ZSTD(1))
) ENGINE = MergeTree()
ORDER BY (trace_id, start_time, span_id);

CREATE TABLE IF NOT EXISTS pulsetrace.evaluation_results (
    result_id     UUID,
    span_id       UUID,
    trace_id      UUID,
    evaluation_type LowCardinality(String),
    tier_used     UInt8,
    score         Float64,
    confidence    Float64,
    verdict       LowCardinality(String),
    details       String CODEC(ZSTD(1)),
    model_used    Nullable(String) CODEC(ZSTD(1)),
    latency_ms    Float64,
    timestamp     DateTime64(6),
    llm_call_made UInt8
) ENGINE = MergeTree()
ORDER BY (trace_id, timestamp, result_id);
