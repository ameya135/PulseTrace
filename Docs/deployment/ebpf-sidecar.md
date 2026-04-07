# eBPF security sidecar

The `ebpf/` directory contains a **BPF CO-RE skeleton** (`bpf/trace_agent.bpf.c`) and a **Go correlator**
that maps kernel PIDs to PulseTrace `trace_id` / `span_id` pairs and (when wired) publishes enriched
events to Redis (`pt:stream:kernel_events`).

## Requirements

- **Kubernetes** node with **kernel ≥ 5.4** and BPF/tracepoint support enabled.
- **Privileged pod** (`securityContext.privileged: true`) — required for `bpf()` syscalls and tracepoint attach.
- **`PULSETRACE_EBPF_ENABLED=true`** for the correlator process.
- **`PULSETRACE_REDIS_URL`** — Redis connection string for streaming enriched events.
- Host path mount: `/sys/kernel/debug` (see Helm chart) for BPF debugging helpers on some kernels.

## Build

From repository root (Linux recommended for `clang -target bpf`):

```bash
cd ebpf
make bpf correlator   # produces bin/trace_agent.bpf.o and bin/pulsetrace-ebpf-correlator
```

Docker multi-stage build:

```bash
docker build -t pulsetrace/pulsetrace-ebpf-correlator:latest ebpf/
```

## Helm

```bash
helm upgrade --install pulsetrace-ebpf ./ebpf/helm/pulsetrace-ebpf \
  --set redis.url=redis://your-redis:6379/0
```

## Verification

1. DaemonSet pods are **Running** on eligible nodes.
2. Correlator logs show startup (stub exits quickly if `PULSETRACE_EBPF_ENABLED` is not `true`).
3. When fully wired, verify Redis stream `pt:stream:kernel_events` receives JSON payloads with `trace_id` / `span_id`.

## Security considerations

- Privileged workloads are high risk — restrict via RBAC, PodSecurityPolicy/Pod Security Standards, and node pools.
- eBPF programs can observe syscalls cluster-wide on the node; scope deployment carefully.
- Rotate Redis credentials and use TLS where available.
