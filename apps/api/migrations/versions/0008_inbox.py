"""What the inbox needs: why a conversation waits for a person, what is unread, and staff notes.

Revision ID: 0008
Revises: 0007
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE conversations
            ADD COLUMN handoff_reason varchar(60),
            ADD COLUMN handoff_at timestamptz,
            ADD COLUMN unread_count integer NOT NULL DEFAULT 0""")
    op.execute("""
        CREATE TABLE conversation_notes (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            conversation_id uuid NOT NULL,
            author_id uuid,
            body text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id) ON DELETE CASCADE
        )""")
    op.execute("CREATE INDEX ON conversation_notes (tenant_id, conversation_id, created_at)")
    op.execute("REVOKE ALL ON conversation_notes FROM waflow_app")
    op.execute("GRANT SELECT, INSERT ON conversation_notes TO waflow_app")
    op.execute("ALTER TABLE conversation_notes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE conversation_notes FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant ON conversation_notes USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})"
    )


def downgrade() -> None:
    op.execute("DROP TABLE conversation_notes")
    op.execute("ALTER TABLE conversations DROP COLUMN handoff_reason, DROP COLUMN handoff_at, DROP COLUMN unread_count")
