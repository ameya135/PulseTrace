# Air-gapped deployment

Deploy PulseTrace without outbound internet access from application pods.

## Container images

- Mirror all images (`api`, `dashboard`, `collector`, `eval`, `analyzer`, Redis, TimescaleDB, etc.) into a **private registry** reachable only inside the VPC.
- Pin image digests in Helm/Compose; avoid `:latest` in production.

## Model bundles

- Pre-bake Tier 2/3 model weights into an image volume or init-container artifact.
- Set `pt:kv:model_bundle_version` in Redis (see `pulsetrace_core.model_versioning`) and verify SHA-256 checksums on startup.
- Do not mount Hugging Face cache directories that require runtime download without a proxy.

## Network policy

- **Default deny egress** from `api`, `eval`, and `dashboard` namespaces except:
  - DNS (if using in-cluster CoreDNS only).
  - Redis, TimescaleDB, and internal collector endpoints.
- Allow **no** egress to `api.stripe.com`, OpenAI, Anthropic, or public telemetry unless explicitly required; use `PULSETRACE_SLIM_MODE=true` to enforce Tier 4 LLM and external integration blocks at the API/eval layer.

## Secrets

- Store Stripe, LLM keys, and JWT secrets in a KMS-backed secret store; inject as files or env at runtime.
- Never bake secrets into images.

## Updates

- Plan an offline path for security patches: vendor RPMs/debs or rebuild base images in a secure build zone, then promote through the private registry.
