fn main() -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    tonic_build::configure()
        .build_server(true)
        .compile(
            &["proto/opentelemetry/proto/collector/trace/v1/trace_service.proto"],
            &["proto"],
        )?;
    Ok(())
}
