# Sprint 4: Durable Message Processing and Queues Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Stored webhooks become contacts, conversations and messages; sends go through a queue with retries; nothing is lost when a worker or Redis stops.

**Architecture:** PostgreSQL is the source of truth for pending work. Celery only carries ids, after the row is committed; a sweeper re-queues anything left behind. No Redis state is needed for correctness.

**Spec:** `WAFlow_AI_Implementation_Blueprint.md`, sections 6.2, 6.3, 8 and 18 (Sprint 4).

## Global Constraints

- Branch `sprint4`; stage files by name; no `docker compose down -v` on the dev volume.
- Task arguments are UUIDs only. Phone numbers, message text, payloads and tokens never reach logs or Redis.
- Every new tenant table has forced row-level security.
- Enqueue after commit; a publish failure never fails the request.
- Inbound and outbound use separate queues, `inbound` and `outbound`; late acks, prefetch 1, visibility timeout 600 s.

## Decisions

- **Outbound is at most once.** A message is committed as `sending` before Meta is called. A `sending` row found by the next worker, or a timeout after the request left, becomes `failed` / `outcome_unknown`. A customer is never messaged twice by a retry we are unsure of.
- **Retried:** connect failures, 5xx and rate limits, at most 5 attempts, backoff `min(300, 5 * 2^n)` s with jitter.
- **Serialization:** a session advisory lock per conversation for sending (oldest first); a transaction advisory lock per contact for receiving, and per provider message id for statuses.
- **Order:** history sorts by the provider's timestamp (inbound) or creation time (outbound), then id.
- **Statuses only move forward** (queued, sent, delivered, read; `played` counts as read). `failed` applies unless already delivered or read. Every status is kept in `message_delivery_events`.
- **Contacts** are found by provider user id or phone; either may be missing.
- **Consent:** a whole message `stop` or `unsubscribe` opts out, `start` opts in; only a newer one wins. Sending to an opted-out contact is refused.
- Events other than messages and statuses are stored as `ignored`.
- `POST /whatsapp/messages` returns 202 `{message_id, status}`; Meta errors become the message's status.

## Review Focus

- Redis down while a webhook arrives: still 200, processed later (Tasks 2, 5).
- The sweeper, running without a tenant, finds every tenant's pending work (Task 5).
- A status arrives before the send has recorded Meta's id (Task 3).
- A worker dies mid-send: no second message, and the failure is visible (Task 4).
- A sender with no phone number (Task 2).

---

### Task 1: Schema

**Files:** `migrations/versions/0004_messaging.py`, `models/tables.py`, `core/permissions.py`, `tests/conftest.py`, `tests/test_rls.py`.

**Interfaces:** tables `contacts`, `conversations`, `messages`, `message_delivery_events`; `webhook_events` gains `attempts`, `next_attempt_at`, `correlation_id`; `pending_work(older_than interval) -> (kind, id, tenant_id)`; `queue_metrics() -> (name, status, total)`; permission `conversations.read` (owner, admin, manager, agent).

### Task 2: Queue and inbound messages

**Files:** `workers/queue.py`, `workers/tasks.py`, `services/inbound.py`, `services/contacts.py`, `services/webhooks.py`, `tests/test_inbound.py`.

**Interfaces:** `queue.publish(name, *ids, countdown=0) -> None`; `inbound.process(tenant_id, event_id)`; `contacts.resolve(context, phone, user_id, name) -> Contact`; `contacts.open_conversation(context, contact) -> Conversation`.

- [ ] Failing tests: message stored once; duplicate event; missing `from`; text and other types; opt-out; two tenants; concurrent messages in one conversation; publish failure; failure retried then dead-lettered.

### Task 3: Delivery statuses

**Files:** `services/delivery.py`, `tests/test_delivery.py`.

- [ ] Failing tests: forward only; out of order; failed; status before the send is recorded.

### Task 4: Outbound

**Files:** `services/outbound.py`, `services/whatsapp.py`, `api/v1/whatsapp.py`, `integrations/meta_whatsapp/client.py` (`MetaError.ambiguous`), `tests/test_outbound.py`, `tests/test_whatsapp_api.py`.

**Interfaces:** `outbound.queue_message(context, account_id, to, text_body, template) -> Message`; `outbound.deliver(tenant_id, conversation_id)`.

- [ ] Failing tests: queued then sent; order; retry then give up; permanent error; read timeout; orphaned `sending`; opted out; disconnected.

### Task 5: Sweeper, metrics, worker

**Files:** `workers/celery_app.py`, `workers/tasks.py`, `api/v1/platform.py`, `docker-compose.yml`, `tests/test_sweeper.py`.

- [ ] Failing tests: stale work of two tenants is re-queued; fresh work is not; metrics for platform admins only.

### Task 6: History routes, subscription, docs, live check

**Files:** `api/v1/conversations.py`, `schemas/conversations.py`, `integrations/meta_whatsapp/client.py` (`subscribe_app(waba_id)`), `services/whatsapp.py`, `cli.py`, ADR 0006, runbook, README.

- [ ] `GET /conversations`, `GET /conversations/{id}/messages`; `connect` subscribes the app; slug is case-insensitive.
- [ ] Live: send, reply, statuses; stop Redis, post a signed webhook, start Redis, see it processed.

## Deferred

- AI replies (Sprint 5), media download (Sprint 6), assignment and handoff (Sprint 8), screens (Sprint 9), per-tenant send limits (Sprint 10).
