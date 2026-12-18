# 0003: Celery on Redis

**Status:** accepted (Sprint 1)

**Context:** Webhooks must return quickly; LLM calls and sends happen outside the request.

**Decision:** Celery with Redis as broker (database 1) and result backend (database 2). Beat runs inside the worker.

**Consequences:** Redis is not the system of record: events are stored in PostgreSQL before they are queued
(Sprint 3). Beat moves to its own process before the worker is ever run more than once.
