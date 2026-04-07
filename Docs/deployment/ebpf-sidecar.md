# eBPF security sidecar

The `ebpf/` directory contains BPF programs (`bpf/trace_agent.bpf.c`) for **execve**, **openat**, **connect**, and **close** tracepoints, a **Go correlator** that maps kernel PIDs to PulseTrace `trace_id` / `span_id`, and a **Redis publisher** to `pt:stream:kernel_events`.

## Requirements

- **Kubernetes** node with **kernel ≥ 5.4** and BPF/tracepoint support enabled.
- **Privileged pod** (`securityContext.privileged: true`) — required for `bpf()` syscalls and tracepoint attach.
- **`PULSETRACE_EBPF_ENABLED=true`** for the correlator process.
- **`PULSETRACE_REDIS_URL`** — Redis connection string (e.g. `redis://redis:6379/0`).
- **`PULSETRACE_EBPF_REGISTER_ADDR`** — HTTP listen address for PID registration (default `:8080`).
- Host path mount: `/sys/kernel/debug` (see Helm chart) for BPF debugging helpers on some kernels.

## Registration API

Processes (or the PulseTrace agent) register which PID belongs to which trace:

- `POST /register` — JSON `{"pid": <int>, "trace_id": "<hex>", "span_id": "<hex>"}`
- `DELETE /register/{pid}` — remove mapping

The correlator enricishes kernel events for registered PIDs and publishes JSON to Redis stream **`pt:stream:kernel_events`** with fields including `trace_id`, `span_id`, `syscall`, `pid`, `filename`, `timestamp_ns`, `fd`, `port`, `addr` (IPv4 host order for connect).

## Build

From repository root (Linux recommended for `clang -target bpf`):

```bash
cd ebpf
make bpf correlator   # produces bin/trace_agent.bpf.o and bin/pulsetrace-ebpf-correlator
```

Optional: set `PULSETRACE_BPF_OBJECT=/opt/pulsetrace/trace_agent.bpf.o` if the object lives outside the default `bin/` path.

Docker multi-stage build:

```bash
docker build -t pulsetrace/pulsetrace-ebpf-correlator:latest ebpf/
```

## Helm

```bash
helm upgrade --install pulsetrace-ebpf ./ebpf/helm/pulsetrace-ebpf \
  --set redis.url=redis://your-redis:6379/0
```

The DaemonSet exposes container port **8080** for the registration API. Restrict with NetworkPolicy as needed.

## Verification

1. DaemonSet pods are **Running** on eligible nodes.
2. Correlator logs show `loading BPF object` and `eBPF correlator running`.
3. Redis stream `pt:stream:kernel_events` receives JSON payloads (use `XREAD` or the dashboard consumer).

## Security considerations

- Privileged workloads are high risk — restrict via RBAC, Pod Security Standards, and node pools.
- eBPF programs can observe syscalls cluster-wide on the node; scope deployment carefully.
- Rotate Redis credentials and use TLS where available.
- The registration HTTP endpoint must not be exposed publicly without authentication (use NetworkPolicy, mTLS, or sidecar auth in production).
