"""Documents and their searchable pieces, tenants' own model keys, and what each model call was for.

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

GRANTS = {
    "tenant_model_keys": "SELECT, INSERT, UPDATE, DELETE",
    "documents": "SELECT, INSERT, UPDATE, DELETE",
    "document_chunks": "SELECT, INSERT, DELETE",
}

_WORK = """
    (SELECT 'event', e.id, e.tenant_id FROM webhook_events e
      WHERE e.processing_status = 'received' AND e.tenant_id IS NOT NULL
        AND coalesce(e.next_attempt_at, e.received_at) < now() - older_than
      ORDER BY e.received_at LIMIT 500)
    UNION ALL
    (SELECT DISTINCT 'conversation', m.conversation_id, m.tenant_id FROM messages m
      WHERE m.provider_status IN ('queued', 'sending')
        AND coalesce(m.next_attempt_at, m.updated_at) < now() - older_than
      LIMIT 500)
    UNION ALL
    (SELECT 'run', r.id, r.tenant_id FROM agent_runs r
      WHERE r.status = 'pending' AND coalesce(r.next_attempt_at, r.updated_at) < now() - older_than
      ORDER BY r.created_at LIMIT 500)
"""
# Reading a large file takes minutes, so a document waits longer before it is queued again.
_DOCUMENTS = """
    UNION ALL
    (SELECT 'document', d.id, d.tenant_id FROM documents d
      WHERE d.processing_status = 'processing' AND d.updated_at < now() - older_than - interval '5 minutes'
      ORDER BY d.created_at LIMIT 100)
"""


def _pending_work(body: str) -> None:
    op.execute(f"""
        CREATE OR REPLACE FUNCTION pending_work(older_than interval)
        RETURNS TABLE (kind text, id uuid, tenant_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$ {body} $$""")


def upgrade() -> None:
    op.execute("""
        CREATE TABLE tenant_model_keys (
            tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
            secret_ref text NOT NULL,
            last4 varchar(4) NOT NULL,
            last_error varchar(60),
            updated_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        CREATE TABLE documents (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            filename varchar(255) NOT NULL,
            object_key text NOT NULL,
            mime_type varchar(100) NOT NULL,
            size_bytes integer NOT NULL,
            sha256 char(64) NOT NULL,
            processing_status varchar(20) NOT NULL DEFAULT 'processing'
                CHECK (processing_status IN ('processing', 'ready', 'failed')),
            error_message varchar(500),
            attempts integer NOT NULL DEFAULT 0,
            embedding_model varchar(100),
            created_by uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            processed_at timestamptz,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, sha256)
        )""")
    op.execute("""
        CREATE TABLE document_chunks (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            document_id uuid NOT NULL,
            chunk_index integer NOT NULL,
            content text NOT NULL,
            embedding vector(1536) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (document_id, chunk_index),
            FOREIGN KEY (tenant_id, document_id) REFERENCES documents (tenant_id, id) ON DELETE CASCADE
        )""")
    op.execute("CREATE INDEX ON document_chunks (tenant_id, document_id)")

    op.execute("ALTER TABLE llm_usage ADD COLUMN kind varchar(20) NOT NULL DEFAULT 'chat'")
    op.execute("ALTER TABLE llm_usage ADD COLUMN document_id uuid")
    op.execute("ALTER TABLE llm_usage ADD COLUMN key_source varchar(10) NOT NULL DEFAULT 'shared'")
    op.execute("ALTER TABLE llm_usage DROP CONSTRAINT llm_usage_run_id_attempt_key")
    op.execute("ALTER TABLE llm_usage ADD CONSTRAINT llm_usage_once UNIQUE (run_id, attempt, kind)")
    op.execute("ALTER TABLE agent_runs ADD COLUMN sources jsonb NOT NULL DEFAULT '[]'")

    for table, privileges in GRANTS.items():
        op.execute(f"REVOKE ALL ON {table} FROM waflow_app")
        op.execute(f"GRANT {privileges} ON {table} TO waflow_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant ON {table} USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})")

    # The sweeper's function runs as the owner, which forced row security would otherwise blind.
    op.execute("CREATE POLICY operators ON documents FOR SELECT TO waflow_owner USING (true)")
    _pending_work(_WORK + _DOCUMENTS)


def downgrade() -> None:
    _pending_work(_WORK)
    op.execute("ALTER TABLE agent_runs DROP COLUMN sources")
    op.execute("DELETE FROM llm_usage WHERE kind <> 'chat'")
    op.execute("ALTER TABLE llm_usage DROP CONSTRAINT llm_usage_once")
    op.execute("ALTER TABLE llm_usage ADD CONSTRAINT llm_usage_run_id_attempt_key UNIQUE (run_id, attempt)")
    op.execute("ALTER TABLE llm_usage DROP COLUMN kind, DROP COLUMN document_id, DROP COLUMN key_source")
    op.execute("DROP TABLE document_chunks, documents, tenant_model_keys")
