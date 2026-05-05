# Module: eBPF Sidecar & AISPM

**Directories:** `ebpf/`, `aispm/`
**Languages:** C (eBPF kernel programs), Go (userspace correlator), Python (AISPM)

---

## eBPF Security Sidecar

### Purpose
An optional, Kubernetes-only privileged container that captures **kernel-level system calls** made by agent workloads and correlates them with application-level trace spans. This provides visibility into what agents are actually doing at the OS level — file access, network connections, process execution — regardless of what the agent framework reports.

### Why eBPF?
Traditional application instrumentation (SDK hooks) only sees what the framework exposes. But agents can make system calls that the framework doesn't know about: opening files, making network connections to unexpected hosts, executing child processes. eBPF attaches probes to kernel tracepoints, capturing these events with near-zero overhead.

### Kernel Program (`bpf/trace_agent.bpf.c`)
A BPF program that attaches to four syscall tracepoints:
- **`execve`** — process execution (child process spawning)
- **`openat`** — file open operations
- **`connect`** — network socket connections (parses sockaddr for IP/port)
- **`close`** — file descriptor cleanup

Each event is emitted to a **perf buffer** (`events` map) as a fixed-size struct with PID, syscall type, and relevant metadata. The kernel program is intentionally minimal — all enrichment happens in userspace.

### Correlator (`correlator/correlator.go`)
Maps kernel events to application traces. `Correlator` maintains a PID → (trace_id, span_id) registry. When the agent runtime registers a process with its trace context (`RegisterTraceContext`), all subsequent kernel events from that PID are enriched with the trace and span IDs.

`KernelEvent` → `EnrichedEvent` — the enriched event includes the original syscall data plus the trace context, creating a unified view of what happened at the OS level during a specific span.

### Deployment (`helm/pulsetrace-ebpf/`)
Deployed as a Kubernetes DaemonSet via Helm. Requires privileged pod security context and explicit opt-in (`PULSETRACE_EBPF_ENABLED=true`). The sidecar runs on every node and captures events for all agent containers.

---

## AISPM (AI Security Posture Management)

### Purpose
AISPM quantifies the **security risk** of each agent in the system based on its behavior (tool access, error patterns, cost, quality) and estimates the **blast radius** if an agent is compromised or behaves unexpectedly. A policy engine then evaluates rules against these risk profiles.

### Risk Scorer (`aispm/risk_scorer.py`)
Computes a **0–1000 risk score** from an `AgentRiskProfile`:

```
AgentRiskProfile includes:
- tool_count: number of tools the agent has access to
- dangerous_tool_names: tools in a heuristic "danger set" (file write, code exec, etc.)
- error_rate: percentage of spans with error status
- avg_cost_usd: average cost per span
- eval_score_avg: average evaluation quality score
- handoff_count: number of agent-to-agent handoffs
- cross_framework: whether the agent communicates across framework boundaries
```

The scoring uses weighted components (explicit weights summing to 1.0) with nonlinear amplification above 0.55 — high-risk agents get disproportionately higher scores.

### Policy Engine (`aispm/policy_engine.py`)
An ordered list of `Policy` objects, each with conditions: risk threshold, maximum tool count, allowed scope (framework, tool name patterns). `PolicyEngine.evaluate(profile)` checks policies in order and returns the first violation's decision: `allow`, `warn`, `halt`, or `reroute`.

Policies are stored in the `aispm_policies` database table and loaded into memory at API server startup. The in-memory engine avoids per-request DB queries.

### Blast Radius Estimator (`aispm/blast_radius.py`)
Forward BFS on the agent handoff/tool edge graph to estimate how many downstream agents would be affected if a given agent is compromised. Severity is computed from reach (number of reachable agents) plus a heuristic for dangerous tool permissions.

### API Integration (`api/routers/aispm.py`)
The AISPM API aggregates span/evaluation data from TimescaleDB, computes risk scores, runs policy evaluation, and estimates blast radius. The combined dashboard endpoint merges all three into a single response.

---

## Why These Features Exist Together

eBPF and AISPM address the same concern from different angles:

- **eBPF answers "what is happening?"** at the kernel level — syscalls, network connections, file access.
- **AISPM answers "how risky is it?"** at the application level — tool access patterns, quality metrics, blast radius.

Together, they provide a security posture management layer for AI agent systems, which is increasingly important as agents gain access to powerful tools (web browsing, code execution, database access).

---

## Where To Look

| File | Purpose |
|------|---------|
| `ebpf/bpf/trace_agent.bpf.c` | Kernel BPF program (4 tracepoints) |
| `ebpf/correlator/correlator.go` | PID → trace context correlation |
| `ebpf/internal/loader/loader.go` | BPF program loading |
| `ebpf/internal/publisher/redis.go` | Enriched events → Redis |
| `ebpf/helm/pulsetrace-ebpf/` | Kubernetes deployment |
| `aispm/aispm/risk_scorer.py` | 0–1000 risk scoring |
| `aispm/aispm/policy_engine.py` | Ordered policy evaluation |
| `aispm/aispm/blast_radius.py` | Forward BFS blast radius |
| `api/routers/aispm.py` | AISPM REST endpoints |
