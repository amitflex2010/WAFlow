"""WhatsApp accounts, their secrets, and received webhook events.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

GRANTS = {
    "secrets": "SELECT, INSERT, DELETE",
    "whatsapp_accounts": "SELECT, INSERT, UPDATE",
    "webhook_events": "SELECT, INSERT, UPDATE",
}


def upgrade() -> None:
    op.execute("""
        CREATE TABLE secrets (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            ciphertext text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE whatsapp_accounts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            waba_id varchar(64) NOT NULL,
            phone_number_id varchar(64) NOT NULL,
            display_phone_number varchar(32) NOT NULL,
            business_name varchar(200) NOT NULL,
            access_token_secret_ref varchar(200),
            connection_status varchar(30) NOT NULL
                CHECK (connection_status IN ('connected', 'token_invalid', 'disconnected')),
            quality_status varchar(30),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute(
        "CREATE UNIQUE INDEX whatsapp_accounts_live_number ON whatsapp_accounts (phone_number_id) "
        "WHERE connection_status <> 'disconnected'"
    )
    op.execute("CREATE INDEX ON whatsapp_accounts (tenant_id)")
    op.execute("""
        CREATE TABLE webhook_events (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            dedupe_key varchar(300) UNIQUE,
            provider_event_id varchar(200),
            phone_number_id varchar(64),
            tenant_id uuid REFERENCES tenants(id) ON DELETE CASCADE,
            event_type varchar(60) NOT NULL,
            payload jsonb NOT NULL,
            processing_status varchar(30) NOT NULL,
            received_at timestamptz NOT NULL DEFAULT now(),
            processed_at timestamptz,
            error_code varchar(60)
        )""")
    op.execute("CREATE INDEX ON webhook_events (tenant_id, received_at)")

    for table, privileges in GRANTS.items():
        op.execute(f"REVOKE ALL ON {table} FROM waflow_app")
        op.execute(f"GRANT {privileges} ON {table} TO waflow_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

    for table in ("secrets", "whatsapp_accounts"):
        op.execute(f"CREATE POLICY tenant ON {table} USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})")
    # Events for a number nobody has connected are kept, but no tenant can read them.
    op.execute(
        f"CREATE POLICY tenant ON webhook_events USING (tenant_id = {TENANT}) "
        f"WITH CHECK (tenant_id = {TENANT} OR tenant_id IS NULL)"
    )
    op.execute("CREATE POLICY operators ON webhook_events FOR SELECT TO waflow_owner USING (true)")

    # A webhook arrives with no tenant set. This is the one narrow way to find it.
    op.execute("CREATE POLICY resolve ON whatsapp_accounts FOR SELECT TO waflow_owner USING (true)")
    op.execute("""
        CREATE FUNCTION whatsapp_tenant(number text) RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$ SELECT tenant_id FROM whatsapp_accounts
              WHERE phone_number_id = number AND connection_status <> 'disconnected' $$
    """)
    op.execute("REVOKE ALL ON FUNCTION whatsapp_tenant(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION whatsapp_tenant(text) TO waflow_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION whatsapp_tenant(text)")
    op.execute(f"DROP TABLE {', '.join(GRANTS)}")
