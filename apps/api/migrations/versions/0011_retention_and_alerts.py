"""Remove old customer content, and tell how long the oldest work has waited.

Both act across businesses, so they are functions of the schema owner that the application may call.

Revision ID: 0011
Revises: 0010
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

# What the owner needs beyond what it could already read.
POLICIES = [
    ("messages", "DELETE"),
    ("webhook_events", "DELETE"),
    ("webhook_events", "UPDATE"),
    ("conversation_notes", "SELECT"),
    ("conversation_notes", "DELETE"),
]


def upgrade() -> None:
    for table, command in POLICIES:
        check = " WITH CHECK (true)" if command == "UPDATE" else ""
        op.execute(
            f"CREATE POLICY retention_{command.lower()} ON {table} FOR {command} TO waflow_owner USING (true){check}"
        )
    op.execute("""
        CREATE FUNCTION purge_old_data(content_before timestamptz, payload_before timestamptz, batch integer)
        RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
        DECLARE total bigint := 0; found bigint;
        BEGIN
            DELETE FROM messages WHERE id IN
                (SELECT id FROM messages WHERE created_at < content_before LIMIT batch);
            GET DIAGNOSTICS found = ROW_COUNT; total := total + found;
            DELETE FROM conversation_notes WHERE id IN
                (SELECT id FROM conversation_notes WHERE created_at < content_before LIMIT batch);
            GET DIAGNOSTICS found = ROW_COUNT; total := total + found;
            DELETE FROM webhook_events WHERE id IN
                (SELECT id FROM webhook_events WHERE received_at < content_before LIMIT batch);
            GET DIAGNOSTICS found = ROW_COUNT; total := total + found;
            UPDATE webhook_events SET payload = '{}'::jsonb WHERE id IN
                (SELECT id FROM webhook_events WHERE received_at < payload_before
                    AND payload <> '{}'::jsonb AND processing_status <> 'received' LIMIT batch);
            GET DIAGNOSTICS found = ROW_COUNT; total := total + found;
            RETURN total;
        END $$""")
    op.execute("""
        CREATE FUNCTION work_ages() RETURNS TABLE (name text, seconds bigint)
        LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
            SELECT 'events', coalesce(extract(epoch FROM now() - min(received_at)), 0)::bigint
              FROM webhook_events WHERE processing_status = 'received' AND tenant_id IS NOT NULL
            UNION ALL
            SELECT 'outbound', coalesce(extract(epoch FROM now() - min(created_at)), 0)::bigint
              FROM messages WHERE provider_status IN ('queued', 'sending')
            UNION ALL
            SELECT 'runs', coalesce(extract(epoch FROM now() - min(created_at)), 0)::bigint
              FROM agent_runs WHERE status = 'pending'
        $$""")
    for function in ("purge_old_data(timestamptz, timestamptz, integer)", "work_ages()"):
        op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO waflow_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION work_ages()")
    op.execute("DROP FUNCTION purge_old_data(timestamptz, timestamptz, integer)")
    for table, command in POLICIES:
        op.execute(f"DROP POLICY retention_{command.lower()} ON {table}")
