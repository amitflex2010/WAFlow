"""Tenants, users, memberships, settings, sessions, mail tokens and the audit log.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Transaction-local settings; an unset or emptied setting matches nothing.
TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"
ROLES = "('owner', 'admin', 'manager', 'agent', 'viewer')"

# What the application role may do. Anything not listed here it cannot do.
GRANTS = {
    "tenants": "SELECT, INSERT, UPDATE",
    "users": "SELECT, INSERT, UPDATE",
    "tenant_users": "SELECT, INSERT, UPDATE, DELETE",
    "tenant_settings": "SELECT, INSERT, UPDATE, DELETE",
    "platform_admins": "SELECT",
    "auth_sessions": "SELECT, INSERT, UPDATE, DELETE",
    "email_tokens": "SELECT, INSERT, UPDATE, DELETE",
    "audit_logs": "SELECT, INSERT",
}


def upgrade() -> None:
    op.execute("""
        CREATE TABLE tenants (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name varchar(200) NOT NULL CHECK (btrim(name) <> ''),
            slug varchar(100) NOT NULL UNIQUE,
            industry varchar(50) NOT NULL,
            status varchar(30) NOT NULL DEFAULT 'active'
                CHECK (status IN ('pending', 'active', 'suspended', 'cancelled', 'deleted')),
            timezone varchar(60) NOT NULL DEFAULT 'Asia/Kolkata',
            locale varchar(20) NOT NULL DEFAULT 'en-IN',
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email varchar(320) NOT NULL UNIQUE CHECK (email = lower(btrim(email))),
            password_hash text NOT NULL,
            full_name varchar(200) NOT NULL,
            status varchar(30) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute(f"""
        CREATE TABLE tenant_users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role varchar(30) NOT NULL CHECK (role IN {ROLES}),
            status varchar(30) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, user_id)
        )""")
    op.execute("CREATE INDEX ON tenant_users (user_id)")
    op.execute("""
        CREATE TABLE tenant_settings (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            setting_key varchar(100) NOT NULL,
            setting_value jsonb NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, setting_key)
        )""")
    op.execute("""
        CREATE TABLE platform_admins (
            user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE auth_sessions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            active_tenant_id uuid REFERENCES tenants(id) ON DELETE SET NULL,
            access_hash text NOT NULL UNIQUE,
            access_expires_at timestamptz NOT NULL,
            refresh_hash text NOT NULL UNIQUE,
            previous_refresh_hash text,
            rotated_at timestamptz,
            refresh_expires_at timestamptz NOT NULL,
            revoked_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX ON auth_sessions (user_id)")
    op.execute(f"""
        CREATE TABLE email_tokens (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            token_hash text NOT NULL UNIQUE,
            purpose varchar(30) NOT NULL CHECK (purpose IN ('password_reset', 'invitation')),
            email varchar(320) NOT NULL,
            user_id uuid REFERENCES users(id) ON DELETE CASCADE,
            tenant_id uuid REFERENCES tenants(id) ON DELETE CASCADE,
            role varchar(30) CHECK (role IN {ROLES}),
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX ON email_tokens (purpose, email, created_at)")
    op.execute("""
        CREATE TABLE audit_logs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid REFERENCES tenants(id) ON DELETE CASCADE,
            actor_type varchar(30) NOT NULL CHECK (actor_type IN ('user', 'system', 'webhook', 'worker')),
            actor_id uuid,
            action varchar(100) NOT NULL,
            resource_type varchar(50),
            resource_id uuid,
            correlation_id varchar(64),
            metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX ON audit_logs (tenant_id, created_at)")

    for table, privileges in GRANTS.items():
        op.execute(f"REVOKE ALL ON {table} FROM waflow_app")
        op.execute(f"GRANT {privileges} ON {table} TO waflow_app")

    for table in ("tenant_users", "tenant_settings", "audit_logs"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

    # A user may list their own memberships (to pick a workspace); every write needs the tenant.
    op.execute(f"CREATE POLICY read ON tenant_users FOR SELECT USING (tenant_id = {TENANT} OR user_id = {USER})")
    op.execute(f"CREATE POLICY ins ON tenant_users FOR INSERT WITH CHECK (tenant_id = {TENANT})")
    op.execute(
        f"CREATE POLICY upd ON tenant_users FOR UPDATE USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})"
    )
    op.execute(f"CREATE POLICY del ON tenant_users FOR DELETE USING (tenant_id = {TENANT})")
    op.execute(
        f"CREATE POLICY tenant ON tenant_settings USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})"
    )
    # Events that belong to no tenant (a failed sign-in) can be written but are read by nobody here.
    op.execute(
        f"CREATE POLICY tenant ON audit_logs USING (tenant_id = {TENANT}) "
        f"WITH CHECK (tenant_id = {TENANT} OR tenant_id IS NULL)"
    )
    # The schema owner may read the whole trail, for operators investigating sign-in attempts.
    op.execute("CREATE POLICY operators ON audit_logs FOR SELECT TO waflow_owner USING (true)")


def downgrade() -> None:
    op.execute(f"DROP TABLE {', '.join(GRANTS)}")
