# Sprint 9: Platform Admin and Operations Views

**Spec:** blueprint section 18 (Sprint 9), 7.7, 4.3, 13.2. **Branch:** `sprint9`.

**Goal:** the super admin runs the platform without touching the database; a business sees its own connection status.

## Global Constraints
- Platform routes need the platform-admin check, never a tenant role.
- Platform views carry counts, codes and ids: no message text, phone numbers, file names or keys.
- Cross-tenant figures are read one tenant at a time, under that tenant's row-level security context.
- Status changes and disconnects are audited.

## Decisions
- A suspended business: nothing is sent (queued messages fail as `tenant_suspended` and are not resent on
  reactivation), the assistant does not answer, staff cannot change anything, incoming messages are still kept.
- Usage is in tokens. No money figures until prices exist (Sprint 10).
- Failed jobs are listed, not retried from this screen.

## Review Focus
- A tenant owner calling any platform route: 403.
- A message queued before suspension: never sent.
- A broken dependency shows as down on the health view instead of failing the whole view.

## Tasks (failing tests first, then implement, check, commit)
1. **API:** `GET /platform/usage?days=`, `GET /platform/jobs/failed`, `GET /platform/health`,
   `DELETE /platform/tenants/{id}/whatsapp`; suspension blocks sending.
2. **Super admin screen:** tabs Tenants, Overview, Failed jobs, Health; suspend/reactivate with a reason; disconnect.
3. **Business screen:** WhatsApp connection section.
4. **Docs and live check:** runbook for suspension, README; rebuild; load the screens.

## Not in this sprint
Plans, subscriptions, costs, an audit log screen, retrying jobs.
