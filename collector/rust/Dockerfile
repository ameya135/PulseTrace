# Multi-stage build — requires Docker BuildKit / network for crates.io
FROM rust:1.83-bookworm AS builder
WORKDIR /app
COPY Cargo.toml build.rs ./
COPY proto ./proto
COPY src ./src
RUN cargo build --release

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /app/target/release/pulsetrace-collector-rust /usr/local/bin/
EXPOSE 4317 4318
ENTRYPOINT ["/usr/local/bin/pulsetrace-collector-rust"]
