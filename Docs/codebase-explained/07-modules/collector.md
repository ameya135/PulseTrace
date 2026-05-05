# Module: Span Collector

**Directories:** `collector/go/`, `collector/rust/`, `collector/placeholder/`
**Languages:** Go (primary), Rust (optional high-perf), Python (Phase 1 placeholder)

---

## Purpose

The collector is the **ingestion gateway** — it accepts OTLP spans from user applications and publishes them to Redis Streams for downstream consumption by the analyzer and evaluation engine. It must handle high throughput (target: 10,000 spans/second) with low latency (<5ms P99 from receive to Redis publish).

---

## Why Three Implementations?

This isn't indecision — it's a deliberate phased strategy:

1. **Python placeholder** (`collector/placeholder/`): Ships in Phase 1 Month 1 for rapid prototyping. FastAPI-based, lower throughput, gets teams started quickly. Adequate for development and small deployments.

2. **Go collector** (`collector/go/`): Replaces the placeholder in Phase 1 Month 3–5 with no protocol changes. Go's goroutine model provides the concurrency needed for production throughput. This is the default production collector.

3. **Rust collector** (`collector/rust/`): Phase 3 escape valve. If the Go collector's garbage collector causes measurable span drops at extreme throughput (>50M spans/week), the critical ingestion path is rewritten in Rust for zero-GC deterministic latency. This is a **data-driven decision**, not premature optimization.

---

## Go Collector Architecture

### Entry Point (`main.go`)
Wires the pipeline: `RedisPublisher` → `AsyncPublisher` → `ShardedBatchers` → `ProcessorChain` → dual `HTTPReceiver` + `GRPCReceiver`. Both receivers share the same downstream pipeline, ensuring consistent behavior regardless of ingest protocol.

### Receivers (`internal/receiver/`)
- **`grpc.go`** — OTLP gRPC trace ingestion using the OpenTelemetry Collector's `ptraceotlp` package. Accepts standard OTLP `ExportTraceServiceRequest` messages.
- **`http.go`** — OTLP HTTP `/v1/traces` endpoint. Handles both protobuf and JSON content types, with a fallback "map walk" parser for non-standard JSON payloads. Enforces body size limits (`PULSETRACE_MAX_BODY_BYTES`).
- **`extract.go`** / **`pdata_extract.go`** — Helpers that convert OTel `pdata` span structures into PulseTrace's internal `Span` representation.

### Processors (`internal/processor/`)
- **`sharded.go`** — Distributes spans across N batcher instances (default: `runtime.NumCPU()`) using FNV hash on trace_id. This reduces lock contention while preserving per-trace ordering within a shard.
- **`batch.go`** — Time- and size-triggered micro-batching. Flushes on `maxSize` or ticker. Background goroutine with mutex protection.
- **`async_publish.go`** — Async wrapper that decouples batchers from Redis latency. Spans are queued and published in the background.
- **`pool.go`** — `sync.Pool`-based span allocation recycling to reduce GC pressure.
- **`processor_chain.go`** — Chains multiple `SpanProcessor` plugins for in-pipeline enrichment or filtering.

### Publisher (`internal/publisher/`)
- **`redis.go`** — Writes spans to `pt:stream:spans` via pipelined `XADD` commands. For lifecycle operations (handoff, state_update, etc.), also writes to `pt:stream:events`. Uses approximate trimming (`MAXLEN ~`) to prevent unbounded stream growth.

### Plugin System (`pkg/plugin/`)
- **`processor.go`** — Defines the `SpanProcessor` interface (`OnSpan(ctx, span) error`, `Name() string`). Custom processors are registered at startup via `pulsetrace.config.yaml`.
- **`otlpmap.go`** — Maps OTel attribute keys to PulseTrace-specific attribute names.

---

## Rust Collector Architecture

Mirrors the Go collector's design in async Rust (Tokio):

- **`main.rs`** — Config from env, `RedisPublisher::connect`, dual batchers (one for HTTP, one for gRPC — note: not shared unlike Go), `tokio::select!` for concurrent servers.
- **`receiver/grpc_server.rs`** — Tonic implementation of OTLP `TraceService::export`.
- **`receiver/http_server.rs`** — Axum-based HTTP `/v1/traces`.
- **`processor/batcher.rs`** — `tokio::sync::Mutex` buffer with interval flush task.
- **`publisher/redis_pub.rs`** — Sequential `XADD` per span (not pipelined like Go). Same stream names and format.

---

## Python Placeholder Architecture

- **`main.py`** — FastAPI app with OTLP HTTP receiver, optional gRPC via `grpcio`, Prometheus metrics counters. Lower throughput but zero-config startup.
- **`receiver.py`** / **`receiver_grpc.py`** — Parse OTLP protobuf/JSON into Python dicts.
- **`publisher.py`** — Redis Streams publisher via `redis-py`.

---

## Key Design Decisions

**Why shard by trace_id?** All spans for a given trace should be processed together for graph analysis. Sharding by trace_id ensures per-trace ordering within a shard without global locking.

**Why pipelined XADD in Go?** Redis pipelining sends multiple commands in a single network round-trip, dramatically improving throughput (10–50x for batch writes). The Rust collector doesn't pipeline yet — this is a known difference.

**Why `sync.Pool` for span recycling?** Go's garbage collector pauses are the primary latency risk at high throughput. `sync.Pool` allows span structs to be reused without allocation/deallocation, reducing GC pressure.

**Why approximate MAXLEN trimming?** Exact `MAXLEN` trimming requires Redis to count all entries in the stream, which can be expensive. `MAXLEN ~` (approximate) allows Redis to trim "around" the target length, which is much cheaper and perfectly adequate for observability data.

---

## Where To Look

| File | Purpose |
|------|---------|
| `collector/go/main.go` | Go collector entry point |
| `collector/go/internal/receiver/grpc.go` | gRPC receiver |
| `collector/go/internal/receiver/http.go` | HTTP receiver |
| `collector/go/internal/processor/sharded.go` | Sharded batching |
| `collector/go/internal/publisher/redis.go` | Redis Streams publisher |
| `collector/go/pkg/plugin/processor.go` | Plugin interface |
| `collector/rust/src/main.rs` | Rust collector entry point |
| `collector/placeholder/src/collector/placeholder/main.py` | Python placeholder |
