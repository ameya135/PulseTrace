# Build BPF object + Go correlator on Linux (privileged runtime expects kernel BPF).
FROM golang:1.22-bookworm AS builder
RUN apt-get update && apt-get install -y --no-install-recommends \
    clang llvm libbpf-dev linux-headers-amd64 make \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY go.mod ./
COPY . .
ENV BPF_CFLAGS=-O2 -g -target bpf -D__BPF__ -I/usr/include/x86_64-linux-gnu -Wall
RUN make bpf correlator

FROM debian:12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libbpf1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /app/bin/pulsetrace-ebpf-correlator /usr/local/bin/
COPY --from=builder /app/bin/trace_agent.bpf.o /opt/pulsetrace/
ENV PATH="/usr/local/bin:${PATH}"
ENTRYPOINT ["pulsetrace-ebpf-correlator"]
