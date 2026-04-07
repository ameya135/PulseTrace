# Features (agent-assisted)

## 2026-04-07

- **Operational safety:** Configurable insecure-dev mode for auth; WebSocket credential checks; stricter Stripe webhook handling.
- **Tracing:** MCP outbound headers aligned with recorded spans; improved W3C parent-id handling.
- **Eval service:** End-to-end span consumption with evaluation results published to Redis stream `pt:stream:eval_results`.
- **Collector:** Redis URL parsing in Go; OTLP protobuf ingestion path in Python placeholder.
- **AISPM:** Risk scoring API, blast-radius endpoint, in-memory policies, dashboard Security tab; circuit breakers support `risk_score_threshold` with `max_risk_score` condition.
- **eBPF sidecar:** Go PID→trace correlator, BPF execve skeleton, Docker/Helm/docs under `ebpf/`.
- **Phase 3.3+ (worktree):** eBPF multi-syscall programs + Redis kernel event stream + registration API; API audit log + RBAC matrix + SLIM_MODE; MCP registry spec + traceparent tests; Rust collector optional binary; internal KPI route; anonymous telemetry + model bundle versioning helpers; load-testing script + Chunk 8 ops templates.
- **Audit follow-through (worktree):** Circuit breaker migration `002_*`; AISPM scope/tool permission policy checks; agent cost-trend API + dashboard chart; dual-writer primary+CH for eval results; broader CI jobs; load baseline recorder + dated results markdown for stub HTTP endpoint.
