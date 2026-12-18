"""Contacts, conversations, messages, delivery statuses, and what queued work needs.

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

TABLES = ("contacts", "conversations", "messages", "message_delivery_events")


def upgrade() -> None:
    op.execute("""
        CREATE TABLE contacts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            phone_e164 varchar(20),
            provider_user_id varchar(128),
            display_name varchar(200),
            email varchar(320),
            consent_status varchar(20) NOT NULL DEFAULT 'unknown'
                CHECK (consent_status IN ('unknown', 'opted_in', 'opted_out')),
            consent_source varchar(60),
            consent_updated_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, phone_e164),
            UNIQUE (tenant_id, provider_user_id),
            CHECK (phone_e164 IS NOT NULL OR provider_user_id IS NOT NULL)
        )""")
    op.execute("""
        CREATE TABLE conversations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            contact_id uuid NOT NULL,
            channel varchar(20) NOT NULL DEFAULT 'whatsapp',
            status varchar(20) NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'ai_active', 'human_required', 'human_active', 'resolved', 'closed')),
            assigned_user_id uuid,
            active_agent_id uuid,
            last_message_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            FOREIGN KEY (tenant_id, contact_id) REFERENCES contacts (tenant_id, id) ON DELETE CASCADE
        )""")
    op.execute(
        "CREATE UNIQUE INDEX conversations_one_active ON conversations (tenant_id, contact_id, channel) "
        "WHERE status NOT IN ('resolved', 'closed')"
    )
    op.execute("""
        CREATE TABLE messages (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            conversation_id uuid NOT NULL,
            whatsapp_account_id uuid REFERENCES whatsapp_accounts(id),
            provider_message_id varchar(200),
            direction varchar(10) NOT NULL CHECK (direction IN ('inbound', 'outbound')),
            message_type varchar(30) NOT NULL,
            text_body text,
            media_object_key varchar(300),
            provider_status varchar(20)
                CHECK (provider_status IN ('queued', 'sending', 'accepted', 'sent', 'delivered', 'read', 'failed')),
            source varchar(10) NOT NULL CHECK (source IN ('customer', 'ai', 'human', 'system')),
            metadata jsonb NOT NULL DEFAULT '{}',
            attempts integer NOT NULL DEFAULT 0,
            next_attempt_at timestamptz,
            error_code varchar(60),
            correlation_id varchar(64),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, provider_message_id),
            FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id) ON DELETE CASCADE
        )""")
    op.execute("CREATE INDEX ON messages (tenant_id, conversation_id, created_at)")
    op.execute(
        "CREATE INDEX messages_unsent ON messages (conversation_id, created_at) "
        "WHERE provider_status IN ('queued', 'sending')"
    )
    op.execute("""
        CREATE TABLE message_delivery_events (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            provider_message_id varchar(200) NOT NULL,
            message_id uuid REFERENCES messages(id) ON DELETE CASCADE,
            status varchar(20) NOT NULL CHECK (status IN ('sent', 'delivered', 'read', 'failed')),
            provider_timestamp timestamptz,
            error_code varchar(60),
            received_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, provider_message_id, status)
        )""")
    op.execute("""
        ALTER TABLE webhook_events
            ADD COLUMN attempts integer NOT NULL DEFAULT 0,
            ADD COLUMN next_attempt_at timestamptz,
            ADD COLUMN correlation_id varchar(64)""")
    op.execute("CREATE INDEX ON webhook_events (received_at) WHERE processing_status = 'received'")

    for table in TABLES:
        op.execute(f"REVOKE ALL ON {table} FROM waflow_app")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO waflow_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant ON {table} USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})")

    # The sweeper and the metrics have no tenant. These two functions are all they can see: ids and counts.
    op.execute("CREATE POLICY operators ON messages FOR SELECT TO waflow_owner USING (true)")
    op.execute("""
        CREATE FUNCTION pending_work(older_than interval) RETURNS TABLE (kind text, id uuid, tenant_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
            (SELECT 'event', e.id, e.tenant_id FROM webhook_events e
              WHERE e.processing_status = 'received' AND e.tenant_id IS NOT NULL
                AND coalesce(e.next_attempt_at, e.received_at) < now() - older_than
              ORDER BY e.received_at LIMIT 500)
            UNION ALL
            (SELECT DISTINCT 'conversation', m.conversation_id, m.tenant_id FROM messages m
              WHERE m.provider_status IN ('queued', 'sending')
                AND coalesce(m.next_attempt_at, m.updated_at) < now() - older_than
              LIMIT 500)
        $$""")
    op.execute("""
        CREATE FUNCTION queue_metrics() RETURNS TABLE (name text, status text, total bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
            SELECT 'events', processing_status::text, count(*) FROM webhook_events GROUP BY processing_status
            UNION ALL
            SELECT 'outbound', provider_status::text, count(*) FROM messages
             WHERE direction = 'outbound' GROUP BY provider_status
        $$""")
    for function in ("pending_work(interval)", "queue_metrics()"):
        op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO waflow_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION pending_work(interval)")
    op.execute("DROP FUNCTION queue_metrics()")
    op.execute(f"DROP TABLE {', '.join(reversed(TABLES))}")
    op.execute(
        "ALTER TABLE webhook_events DROP COLUMN attempts, DROP COLUMN next_attempt_at, DROP COLUMN correlation_id"
    )
