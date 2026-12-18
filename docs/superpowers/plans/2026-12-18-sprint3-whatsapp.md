# Sprint 3: WhatsApp Connectivity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** A business's own WhatsApp number is connected to its workspace, signed webhooks are stored against the right tenant, and staff can send a text or template message.

**Architecture:** A Meta adapter in `app/integrations/meta_whatsapp`, a secret store that keeps only references in business tables, and a webhook route that verifies, splits, deduplicates and stores events. No processing of events yet.

**Tech Stack:** As Sprint 2, plus httpx and cryptography.

**Spec:** `WAFlow_AI_Implementation_Blueprint.md`, sections 6.2, 7.3, 8, 15.2 and 18 (Sprint 3).

## Global Constraints

- Branch `sprint3`; stage files by name; no `docker compose down -v` on the dev volume.
- Graph API version `v27.0`, from `META_GRAPH_API_VERSION`; base URL from `META_GRAPH_API_BASE_URL`.
- Webhook: `GET/POST /api/v1/webhooks/meta/whatsapp`. Signature `X-Hub-Signature-256: sha256=<HMAC-SHA256 of the raw body, key META_APP_SECRET>`. No secret configured means refuse. Body at most 3 MB.
- Access tokens are encrypted at rest and never appear in responses, logs, audit rows or errors. Payloads and phone numbers are not logged.
- Every new tenant table has forced row-level security. Tenant for a webhook comes only from `phone_number_id`.
- Permissions: `whatsapp.read` (owner, admin, manager), `whatsapp.send` (owner, admin, manager, agent), `whatsapp.manage` (owner, admin).
- Recipients are E.164 (`^\+[1-9]\d{6,14}$`).

## Review Focus

- A forged, unsigned or re-serialised webhook body is refused (Task 4).
- One request carrying events for two tenants files each under its own (Task 4).
- Meta's retries do not create duplicate rows (Task 4).
- Another tenant's account id cannot be used to send or disconnect (Task 5).
- An expired token is reported and marked, without leaking it (Tasks 2, 5).

---

### Task 1: Schema

**Files:** `migrations/versions/0003_whatsapp.py`, `models/tables.py`, `core/permissions.py`, `tests/conftest.py`, `tests/test_whatsapp_schema.py`.

**Interfaces:** `secrets(id, tenant_id, ciphertext, created_at)`; `whatsapp_accounts` (section 6.2), `connection_status` in `connected, token_invalid, disconnected`, `phone_number_id` unique among accounts not disconnected; `webhook_events` (section 6.2) plus `dedupe_key` unique; function `whatsapp_tenant(phone_number_id) -> uuid` (security definer, execute for the app role only).

- [ ] Failing tests: the function returns the owner of a connected number and nothing for unknown or disconnected ones; another tenant's rows are invisible; two live accounts cannot share a number. Implement; commit.

### Task 2: Secret store and Meta adapter

**Files:** `core/config.py`, `integrations/secrets.py`, `integrations/meta_whatsapp/client.py`, `tests/test_secrets.py`, `tests/test_meta_client.py`.

**Interfaces:** `secrets.store(context, value) -> ref`, `read(context, ref) -> str`, `delete(context, ref)`; `MetaClient(token, transport=None)` with `send_text(phone_number_id, to, body) -> str`, `send_template(phone_number_id, to, name, language, parameters) -> str`, `get_phone_number(phone_number_id) -> dict`; `MetaError(kind, code, retryable)` with kinds `token_invalid` (190, 0), `rate_limited` (4, 80007, 130429, 131048, 131056), `outside_window` (131047), `unavailable` (timeouts, 5xx), `rejected`.

- [ ] Failing tests against a mock transport; implement; commit.

### Task 3: Connecting a number (assisted)

**Files:** `services/whatsapp.py`, `cli.py`, `tests/test_whatsapp_connect.py`.

**Interfaces:** `connect(context, waba_id, phone_number_id, token) -> account`; `python -m app.cli connect-whatsapp SLUG --waba-id X --phone-number-id Y`, token from `META_ACCESS_TOKEN` or a hidden prompt, never an argument.

- [ ] Failing tests: token checked with Meta before anything is stored; reconnect replaces the token; a number live in another tenant is refused; audited. Implement; commit.

### Task 4: Webhooks

**Files:** `api/v1/webhooks.py`, `services/webhooks.py`, `tests/test_webhooks.py`.

**Also:** one row per message (`msg:<id>`) and per status (`status:<id>:<status>`); other changes stored without a key. Unknown numbers are stored with no tenant and status `unresolved`. Messages without `from` are stored like any other.

- [ ] Failing tests: challenge; wrong verify token; good, bad, missing signature; no secret; oversize; bad JSON; two tenants in one body; duplicates; unknown number. Implement; commit.

### Task 5: Account routes and sending

**Files:** `api/v1/whatsapp.py`, `schemas/whatsapp.py`, `tests/test_whatsapp_api.py`.

**Interfaces:** `GET /whatsapp/accounts`, `GET /whatsapp/accounts/{id}/status`, `DELETE /whatsapp/accounts/{id}`, `POST /whatsapp/messages {account_id, to, type: text|template, text?, template?}` -> 201 `{provider_message_id}`. Meta errors: 409 `whatsapp_token_invalid`, 409 `outside_service_window`, 429, 502, 422.

- [ ] Failing tests: roles; other tenant's id 404; each error; disconnect deletes the secret; no token in any response; audit. Implement; commit.

### Task 6: Documentation and live check

- [ ] ADR 0005 (provider integration and the Embedded Signup boundary); runbook for connecting a number; README; `.env.example`.
- [ ] On the running stack: signed sample webhook stored once, bad signature refused. Commit.

## Deferred

- Embedded Signup routes (`/whatsapp/connect/session`, `/callback`): need Meta approval.
- Message, contact and delivery records, queues, retries: Sprint 4. Consent and opt-out: Sprint 4.
- Connection screen: Sprint 9. AWS Secrets Manager adapter: Sprint 12.
