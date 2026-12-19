# Sprint 6: Super Admin Screen and Tenant Sign-In Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** The super admin adds tenants in the browser; nobody else can create one.

**Architecture:** The super admin is the existing platform administrator (`platform_admins`). Its routes live under
`/api/v1/platform` and act on one tenant at a time by setting that tenant's row-level-security context. A temporary
password is a flag on the user that blocks every tenant and platform route until it is changed.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, PostgreSQL RLS, React, pytest, vitest.

**Spec:** `WAFlow_AI_Implementation_Blueprint.md`, §18 Sprint 6, §7.7, §13.3.

## Global Constraints

- No public sign-up: no registration route or screen.
- Passwords and tokens are never returned, logged or audited. A WhatsApp token is checked with Meta and stored encrypted.
- Passwords: 10 to 128 characters.
- Existing tenants keep working.
- Every super admin action is audited with the acting user's id.
- Nothing industry-specific; `industry` is an optional free-text label (stored as `general` when unset).

## Review Focus

1. WhatsApp rejected while creating: the tenant exists once, the reason is shown, connecting again does not duplicate it.
2. An email that already has an account: 409, and no half-made tenant.
3. A temporary password holder calls a tenant API directly: 403 `password_change_required`.
4. A reset of a temporary password while the admin is signed in: their sessions end.
5. A 422 on a form with a token or password must not echo the value back.

---

### Task 1: No public sign-up

**Files:** Modify `api/v1/auth.py`, `schemas/auth.py`, `schemas/tenant.py`, `services/accounts.py`, `cli.py`,
`web/src/{pages/SignIn.tsx,services/api.ts,App.test.tsx}`, `tests/conftest.py`, `tests/test_auth.py`.

**Produces:** `accounts.create_tenant(db, owner_id, name, industry="general", timezone="Asia/Kolkata")`;
`app.cli create-super-admin EMAIL NAME` (password prompted, never an argument); test fixture `register` creating
tenants through services.

- [ ] Tests: `POST /auth/register` → 404/405 and creates no user; the command creates a platform admin once and
  refuses an existing email; the sign-in page has no create-account button. See them fail.
- [ ] Remove the route, schemas and screen; add the command; `Industry` becomes a string of 1 to 50 characters.
- [ ] Full checks, commit.

### Task 2: Temporary passwords

**Files:** Create `migrations/versions/0006_temporary_passwords.py`, `tests/test_password_change.py`. Modify
`models/tables.py`, `api/deps.py`, `api/v1/auth.py`, `schemas/auth.py`.

**Produces:** `users.must_change_password boolean not null default false`; `MeResponse.must_change_password`;
`POST /auth/change-password {current_password, new_password}` → 204 with a new session, all others ended.

- [ ] Tests: flagged user gets 403 `password_change_required` from `/tenant` and `/platform/tenants` but 200 from
  `/auth/me`; change needs the right current password (401 `invalid_credentials`, throttled after 5) and a different
  new one (422); afterwards the flag is clear and an older session is dead; an emailed reset also clears the flag.
- [ ] Implement; full checks, commit.

### Task 3: Super admin APIs

**Files:** Create `services/provisioning.py`, `schemas/platform.py`, `tests/test_provisioning.py`. Modify
`api/v1/platform.py`.

**Produces:**
- `GET /platform/tenants`, `GET /platform/tenants/{id}` → `TenantDetail` = `TenantOut` + `admin {full_name, email,
  must_change_password} | null` + `whatsapp {waba_id, phone_number_id, display_phone_number, connection_status} | null`.
- `POST /platform/tenants {name, timezone, admin {full_name, email, password}, whatsapp? {waba_id, phone_number_id,
  access_token}}` → 201 `TenantDetail` + `whatsapp_error: str | null`.
- `PUT /platform/tenants/{id}/whatsapp` → `TenantDetail`; 409 `number_in_use`, 422 `whatsapp_rejected`. Other numbers
  of the tenant are disconnected.
- `POST /platform/tenants/{id}/admin-password {password}` → 204; acts on the oldest owner; refuses a platform admin
  (409 `is_super_admin`).

- [ ] Tests: create then sign in as the admin (flagged); duplicate email 409 and no tenant added; bad token → tenant
  created once with `whatsapp_error`, then `PUT` connects it; number held by another tenant; password reset ends
  sessions; 401 signed out and 403 tenant owner on all five routes; token and password absent from responses, audit
  rows and 422 bodies.
- [ ] Implement; full checks, commit.

### Task 4: Screens

**Files:** Create `web/src/pages/SuperAdmin.tsx`, `web/src/pages/ChangePassword.tsx`, `web/src/SuperAdmin.test.tsx`.
Modify `App.tsx`, `pages/Workspace.tsx`, `services/api.ts`, `styles.css`.

**Produces:** `/admin` shows the tenant list and add form to a super admin, and refuses others; a super admin with no
business lands there; anyone with `must_change_password` sees only the change screen.

- [ ] Tests: the change screen blocks the workspace; creating sends the fields, omits `whatsapp` when those fields are
  empty, shows `whatsapp_error`; a non-admin at `/admin` sees a refusal; secret inputs are `type="password"`.
- [ ] Implement; `lint`, `test`, `build`; commit.

### Task 5: Docs and live check

- [ ] README and `docs/runbooks/add-a-tenant.md`; rebuild the stack; open `/admin` in the browser and confirm it loads.
  Creating a tenant with real credentials is the user's step. Commit.
