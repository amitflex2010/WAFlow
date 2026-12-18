# 0002: Shared database, row-level security

**Status:** accepted (Sprint 1); applied in Sprint 2

**Context:** Many small tenants; one leak between them is a critical incident.

**Decision:** One PostgreSQL database, `tenant_id` on every tenant-owned table, forced row-level security set per
transaction. The application connects as `waflow_app`, which is not a superuser, lacks `BYPASSRLS` and owns nothing.

**Consequences:** Each tenant table needs a policy and a cross-tenant test. Looking up the tenant for an inbound
webhook needs one narrow database function, because no tenant is set at that point (Sprint 3).

**Exceptions (Sprint 2):** `tenants` and `users` are not tenant-owned and have no policy; they are reached only through
a checked membership or a platform route. `email_tokens` has a `tenant_id` but is looked up by token before any tenant
is known, so its repository filters by tenant and tests cover that. A test fails if any other table with a `tenant_id`
lacks forced row-level security.
