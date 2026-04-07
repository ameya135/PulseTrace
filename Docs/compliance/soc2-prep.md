# SOC 2 Type II — preparation checklist (product)

> **Not legal advice.** Engage a qualified auditor. This checklist maps PulseTrace controls to common SOC 2 themes.

## Trust Services Criteria (illustrative)

| Area        | Control examples | Product / process notes |
|------------|------------------|-------------------------|
| Security   | Access control, vulnerability management | JWT + API key auth; RBAC (`viewer`/`member`/`admin`); `PULSETRACE_SLIM_MODE`; audit log (`api/audit.py`, `/api/v1/audit/logs`). |
| Availability | Backups, DR | Document RPO/RTO for TimescaleDB and Redis; test restores quarterly. |
| Confidentiality | Encryption, data handling | TLS in transit; restrict Redis/DB network policy; no trace payload in anonymous telemetry. |
| Processing integrity | Change management | Git tags, signed commits, CI on `main`. |

## Evidence to collect

- [ ] Access review: who can reach admin APIs (API keys, JWT roles).
- [ ] Audit samples: exports from `/api/v1/audit/logs` for rule changes and HTTP access.
- [ ] Penetration test report (see `Docs/compliance/security-pentest-checklist.md`).
- [ ] Incident response runbook (PagerDuty / on-call).
- [ ] Vendor list (cloud, Stripe, Redis host) and DPAs.

## Before auditor kickoff

1. Freeze a release branch and tag.
2. Export architecture diagram (ARCHITECTURE.md + deployment docs).
3. Run load tests and archive results under `Docs/load-testing/`.
