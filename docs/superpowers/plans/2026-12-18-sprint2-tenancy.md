# Sprint 2: Authentication, Tenants and Isolation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Two businesses register, sign in and manage their own workspace and team, and neither can reach the other's data through the API or the database.

**Architecture:** Extend `apps/api` in place (`api/v1`, `services`, `repositories`, `schemas`, `models`). Opaque access and refresh tokens in HttpOnly cookies, stored hashed. A request-scoped `TenantContext` sets `app.tenant_id` per transaction; forced row-level security does the rest. Auth code is adapted from the user's DocuFlow project.

**Tech Stack:** As Sprint 1, plus argon2-cffi, email-validator, tzdata if needed, and Mailpit for local mail.

**Spec:** `WAFlow_AI_Implementation_Blueprint.md`, sections 4, 6.1, 6.6 (audit_logs), 7.1, 7.2, 7.8, 7.9, 15.1 and 18 (Sprint 2).

## Global Constraints

- Branch `sprint2`; stage files by name; no `docker compose down -v` on the dev volume; no new PostgreSQL extensions.
- API under `/api/v1`. Errors are `{code, message, details, correlation_id}`; `correlation_id` is the request's `X-Request-ID`.
- Roles: `owner, admin, manager, agent, viewer`. Permissions: `tenant.read, tenant.update, settings.read, settings.manage, members.read, members.manage, audit.read`. owner/admin: all; manager: tenant.read, settings.read, members.read; agent, viewer: tenant.read, settings.read. Only an owner grants or removes `owner`; one active owner always remains.
- Tenant status: `pending, active, suspended, cancelled, deleted`; registration creates `active`. Suspended: reads allowed, writes 403 `tenant_suspended`. Cancelled or deleted: 403.
- Access token 15 minutes, refresh token 30 days, rotated on every use. Cookies `waflow_access`, `waflow_refresh` (path `/api/v1/auth`), HttpOnly, SameSite=Lax, Secure unless `COOKIE_SECURE=false`.
- Passwords 10 to 128 characters, argon2. Emails stored lower-case and trimmed.
- The app role gets explicit grants per table (revoke the defaults first). `audit_logs`: SELECT and INSERT only. Every table with `tenant_id` has forced row-level security.
- Membership is re-checked on every request. A `tenant_id` from the browser is only ever checked against membership.
- Logs never contain passwords, tokens, links or email addresses.
- Every new required setting has a working local value in `.env.example` and the `test` service.

## Review Focus

- Two requests or two browser tabs refreshing at once must not sign the person out (Tasks 3, 6).
- A rotated refresh token used again later revokes the session (Task 3).
- A tenant owner calling `/platform/*`, and a platform admin with no membership calling tenant routes (Task 5).
- Two businesses registering with the same name get different slugs (Task 3).
- Forgot-password answers the same for unknown addresses, and repeated guesses are throttled (Task 3).

---

### Task 1: Error format, correlation id, CI actions

**Files:** Create `app/core/errors.py`, `app/core/correlation.py`, `tests/test_errors.py`; modify `middleware/request_log.py`, `main.py`, `.github/workflows/ci.yml`.

**Interfaces:** `ApiError(status: int, code: str, message: str, details=None)`; `correlation_id() -> str`; `install_error_handlers(app)`.

- [ ] Failing tests: unknown route gives 404 with all four keys and `correlation_id` equal to `X-Request-ID`; an `ApiError` keeps its code; invalid input gives 422 `validation_error` with field details and without echoing the submitted value.
- [ ] Implement; set CI actions to the current major versions read from their repositories; commit `feat: consistent error responses with correlation ids`.

### Task 2: Schema, row-level security, tenant context

**Files:** Create `migrations/versions/0002_tenancy.py`, `models/tables.py`, `core/context.py`, `tests/test_rls.py`; modify `core/db.py`, `tests/conftest.py`, `tests/test_migrations.py`.

**Interfaces:** tables `tenants(id, name, slug unique, industry, status, timezone, locale, created_at, updated_at)`, `users(id, email unique, password_hash, full_name, status, ...)`, `tenant_users(id, tenant_id, user_id, role, status, created_at)` unique `(tenant_id, user_id)`, `tenant_settings(id, tenant_id, setting_key, setting_value jsonb, updated_at)`, `platform_admins(user_id)`, `auth_sessions`, `email_tokens(token_hash, purpose, email, user_id, tenant_id, role, expires_at, used_at)`, `audit_logs(id, tenant_id null, actor_type, actor_id, action, resource_type, resource_id, correlation_id, metadata, created_at)`. `set_context(db, *, tenant_id=None, user_id=None)`; `TenantContext(db, tenant_id, actor_type, actor_id, correlation_id, role, permissions)`; `tenant_session(tenant_id, actor_type, actor_id)` context manager for workers.

**Also:** `tenants` is global (no policy; reached only through a context or a platform route). `tenant_users` is readable by tenant or by its own user; written by tenant only. `audit_logs` `WITH CHECK (tenant_id = T OR tenant_id IS NULL)`. `email_tokens` is looked up by token before any tenant is known and is the one documented exception to forced RLS.

- [ ] Failing tests: with A's context the app role sees, updates and deletes none of B's rows and cannot insert with B's id; with no context every tenant table returns 0 rows; on a one-connection pool the next session reuses the backend and has no tenant, after commit and after a failed transaction; `tenant_session` scopes a worker; every table with `tenant_id` has forced RLS except `email_tokens`; the app role cannot write `platform_admins` or change `audit_logs`. Migration test compares with the head revision.
- [ ] Implement; commit `feat: tenancy schema with row-level security`.

### Task 3: Registration, sign-in and tokens

**Files:** Create `core/security.py`, `services/{accounts,sessions,tokens,throttle,email,audit}.py`, `schemas/auth.py`, `api/v1/auth.py`, `middleware/origin.py`, `tests/test_auth.py`; modify `core/config.py`, `docker-compose.yml`, `.env.example`, `requirements.txt`.

**Interfaces:** `POST /auth/register {email, password, full_name, business_name, industry, timezone}` 201; `/auth/login` 204; `/auth/refresh` 204; `/auth/logout` 204; `/auth/forgot-password` 202; `/auth/reset-password {token, password}` 204; `GET /auth/me -> {user, active_tenant_id, memberships[{tenant_id, name, role, status}], permissions, is_platform_admin}`; `PUT /auth/active-tenant {tenant_id}` 204.

**Also:** reusing the just-rotated refresh token within 10 seconds answers 401 `refresh_raced` and changes nothing; later reuse revokes the session. Five failed logins per address in 15 minutes answer 429. State-changing requests with a foreign `Origin` are refused.

- [ ] Failing tests: register, sign in, wrong password and unknown email give the same answer; duplicate email 409; same business name gives a different slug; bad timezone 422; expired access 401; refresh rotates; expired, revoked and reused refresh tokens; logout; reset revokes all sessions and the link works once; throttles; foreign origin 403; audit rows for register, login, failed login, logout, reset.
- [ ] Implement; commit `feat: registration, sign-in and token lifecycle`.

### Task 4: Workspace, settings and team

**Files:** Create `core/permissions.py`, `api/deps.py`, `repositories/{members,settings}.py`, `services/{members,tenants}.py`, `schemas/tenant.py`, `api/v1/{tenant,members}.py`, `tests/{test_tenant,test_members,test_isolation}.py`.

**Interfaces:** `require(permission) -> TenantContext`; repository functions take the context. `GET/PATCH /tenant`, `GET/PUT /tenant/settings`, `GET /tenant/members`, `PATCH/DELETE /tenant/members/{id}`, `GET/POST /tenant/invitations`, `DELETE /tenant/invitations/{id}`, `POST /auth/accept-invitation {token, full_name?, password?}`, `GET /tenant/audit-logs`. Settings keys match `^[a-z][a-z0-9_.]{0,99}$`, values up to 8 KB.

**Also:** an invitation for an existing account is accepted only by signing in as that account. At most 10 invitations per address per business per day.

- [ ] Failing tests: each role against each route; another tenant's member or invitation id is 404 for PATCH and DELETE, and lists show only own rows; last-owner and owner-only rules; suspended and cancelled behaviour; invite, accept (new and existing account), expired and reused link; audit per change.
- [ ] Implement; commit `feat: workspace settings and team management`.

### Task 5: Platform admin

**Files:** Create `api/v1/platform.py`, `cli.py`, `tests/test_platform.py`.

**Interfaces:** `require_platform_admin`; `GET /platform/tenants`, `GET /platform/tenants/{id}`, `PATCH /platform/tenants/{id}/status {status, reason}`; `python -m app.cli grant-platform-admin EMAIL` (and `revoke-platform-admin`), run with the owner URL through the `migrate` service.

- [ ] Failing tests: tenant owner gets 403; admin without membership lists tenants and gets 403 on `/tenant`; suspend and reactivate are audited against the tenant; the CLI grants, revokes and audits, and refuses unknown addresses.
- [ ] Implement; commit `feat: platform administration of tenants`.

### Task 6: Web screens

**Files:** Create `apps/web/src/services/api.ts`, `src/pages/{Register,Login,Workspace,Team,ResetPassword,ForgotPassword,AcceptInvite}.tsx`, tests beside them; modify `App.tsx`, `styles.css`.

**Interfaces:** `api` client with a single shared refresh: on 401 refresh once and retry; `refresh_raced` retries the request.

- [ ] Failing tests: two parallel 401s cause exactly one `/auth/refresh`; register and sign in reach the workspace; server messages are shown; a failed refresh returns to sign-in; team controls appear only with `members.manage`; a server fault is not shown as signed-out.
- [ ] Implement; commit `feat: registration, sign-in and workspace screens`.

### Task 7: Documentation and live check

- [ ] README status, mail and platform-admin instructions; ADR 0004 on tokens; update ADR 0002.
- [ ] All checks pass; from the running stack register two businesses, invite a member through Mailpit and confirm neither sees the other.
- [ ] Commit `docs: sprint 2`.

## Deferred

- Onboarding checklist endpoints and platform screens: Sprint 9.
- Email address verification: not in the blueprint MVP.
