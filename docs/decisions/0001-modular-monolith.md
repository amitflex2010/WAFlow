# 0001: Modular monolith

**Status:** accepted (Sprint 1)

**Context:** One developer, pilot scale.

**Decision:** One FastAPI codebase with module boundaries; the worker runs the same code as a separate process.

**Consequences:** Simple to run and deploy. Webhook processing or AI work can be split out later if load requires it.
