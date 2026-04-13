# Prioritized feature backlog (post gap-analysis)

Order reflects impact vs effort for the LLM/agentic observability product.

1. **Trace replay / playback** — Highest debugging value for multi-agent flows; medium effort (timeline + graph animation).
2. **Export / share traces** — JSON bundle + import; lowers friction for support and reviews; medium effort.
3. **Comparative A/B trace view** — Side-by-side cost, latency, topology; medium effort, builds on existing APIs.
4. **Per-workflow cost budgets + alerting** — Wire `cost_overrun` rules to UI and optional notifications; medium–high effort.
5. **SDK auto-instrumentation** — `auto_instrument()` one-liners per framework; high effort, large support win.
6. **OpenTelemetry Collector compatibility** — Map GenAI semconv to PulseTrace without custom SDK; medium effort.
7. **Streaming token timeline** — Real-time LLM stream chunks in UI; medium effort, needs SDK/collector contract.
8. **General notification channels** — Slack/PagerDuty beyond circuit-breaker webhooks; medium effort.

This list supersedes ad-hoc ideas from the April 2026 codebase audit; implement in order unless product priorities shift.
