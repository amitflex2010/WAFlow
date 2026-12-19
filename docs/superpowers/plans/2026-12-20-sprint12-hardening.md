# Sprint 12: Hardening and Release Readiness

**Spec:** blueprint sections 18 (Sprint 12), 15, 16, 25. **Branch:** `sprint12`.

**Decided by the user (2026-12-20):** hosting not chosen yet; chat messages kept 12 months; alerts by email.

## Out of scope until a host is chosen
TLS, domain, deployment pipeline, production secrets and IAM, external dashboards, pilot onboarding.

## Rulings
- After 30 days a raw WhatsApp event keeps its id and code but loses its content; after 12 months messages, staff
  notes and events are deleted. Contacts, conversations, usage, billing, audit, documents and test runs stay.
- Alerts carry counts only and are sent when a problem starts and when it ends. A dead worker cannot email: an
  outside monitor must watch `/health/jobs`.
- Drills run in a separate Compose project with stand-in providers, never against development data.
- Cost is estimated only from prices the operator sets.

## Tasks (failing tests first, then implement, check, commit)
1. Retention job and tenant export/deletion.
2. Job heartbeat, `/health/jobs`, job ages, alert emails, SMTP sign-in.
3. Production settings guard, security headers, isolation and route sweeps, dependency audit in CI, cost estimate.
4. Scratch stack: load test, provider outages, backup and restore, admin screens looked at.
5. Runbooks, release checklist, README.
