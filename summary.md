# Summary of major changes

| Date       | Request / theme |
|-----------|------------------|
| 2026-04-07 | Implement comprehensive code-review plan: API critical fixes, Tier 3 NLI, MCP/W3C tracing, security hardening (middleware, WebSockets, Stripe), analyzer locking, collector Go/Python fixes, eval pipeline + Tier 4 + main consumer, infra/CI/Dockerfile updates. |
| 2026-04-07 | Phase 3 continuation: complete AISPM (risk API, dashboard, circuit breaker `risk_score_threshold`), eval `sqlalchemy` dep for breaker engine, eBPF correlator + BPF skeleton + Helm + deployment doc in worktree. |
| 2026-04-07 | Phase 3.3–end + Chunk 8: full eBPF wiring, enterprise compliance (audit, RBAC, SLIM_MODE), MCP registry artifacts, Rust OTLP collector + compose profile `rust`, load generator, telemetry/model versioning helpers, KPI endpoint, process/docs templates — implemented in worktree `eval-tier2-tier4-fastapi`. |
