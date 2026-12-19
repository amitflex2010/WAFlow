"""Assistants, their prompt versions, one run per message, and what the models cost.

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

GRANTS = {
    "agents": "SELECT, INSERT, UPDATE",
    # A version that has answered a customer must stay as it was.
    "agent_prompt_versions": "SELECT, INSERT",
    "agent_runs": "SELECT, INSERT, UPDATE",
    "llm_usage": "SELECT, INSERT",
}

_EVENTS_AND_MESSAGES = """
    (SELECT 'event', e.id, e.tenant_id FROM webhook_events e
      WHERE e.processing_status = 'received' AND e.tenant_id IS NOT NULL
        AND coalesce(e.next_attempt_at, e.received_at) < now() - older_than
      ORDER BY e.received_at LIMIT 500)
    UNION ALL
    (SELECT DISTINCT 'conversation', m.conversation_id, m.tenant_id FROM messages m
      WHERE m.provider_status IN ('queued', 'sending')
        AND coalesce(m.next_attempt_at, m.updated_at) < now() - older_than
      LIMIT 500)
"""
_RUNS = """
    UNION ALL
    (SELECT 'run', r.id, r.tenant_id FROM agent_runs r
      WHERE r.status = 'pending' AND coalesce(r.next_attempt_at, r.updated_at) < now() - older_than
      ORDER BY r.created_at LIMIT 500)
"""
_EVENT_AND_OUTBOUND_COUNTS = """
    SELECT 'events', processing_status::text, count(*) FROM webhook_events GROUP BY processing_status
    UNION ALL
    SELECT 'outbound', provider_status::text, count(*) FROM messages
     WHERE direction = 'outbound' GROUP BY provider_status
"""
_RUN_COUNTS = """
    UNION ALL
    SELECT 'runs', status::text, count(*) FROM agent_runs GROUP BY status
"""


def _functions(work: str, counts: str) -> None:
    op.execute(f"""
        CREATE OR REPLACE FUNCTION pending_work(older_than interval)
        RETURNS TABLE (kind text, id uuid, tenant_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$ {work} $$""")
    op.execute(f"""
        CREATE OR REPLACE FUNCTION queue_metrics() RETURNS TABLE (name text, status text, total bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$ {counts} $$""")


def upgrade() -> None:
    op.execute("""
        CREATE TABLE agents (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            name varchar(100) NOT NULL,
            industry_template_id uuid,
            status varchar(20) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'inactive')),
            default_model varchar(100),
            temperature double precision CHECK (temperature BETWEEN 0 AND 2),
            configuration jsonb NOT NULL DEFAULT '{}',
            active_version_id uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id)
        )""")
    op.execute("CREATE UNIQUE INDEX agents_one_active ON agents (tenant_id) WHERE status = 'active'")
    op.execute("""
        CREATE TABLE agent_prompt_versions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            agent_id uuid NOT NULL,
            version integer NOT NULL,
            system_prompt text NOT NULL,
            policy_config jsonb NOT NULL DEFAULT '{}',
            created_by uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (agent_id, version),
            UNIQUE (tenant_id, id),
            FOREIGN KEY (tenant_id, agent_id) REFERENCES agents (tenant_id, id) ON DELETE CASCADE
        )""")
    op.execute("""
        CREATE TABLE agent_runs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            agent_id uuid NOT NULL,
            prompt_version_id uuid NOT NULL,
            conversation_id uuid NOT NULL,
            inbound_message_id uuid NOT NULL UNIQUE,
            reply_message_id uuid,
            status varchar(20) NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'succeeded', 'failed', 'superseded', 'stale', 'skipped')),
            action varchar(30),
            intent varchar(30),
            model varchar(100),
            error_code varchar(60),
            attempts integer NOT NULL DEFAULT 0,
            next_attempt_at timestamptz,
            correlation_id varchar(64),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (tenant_id, agent_id) REFERENCES agents (tenant_id, id) ON DELETE CASCADE,
            FOREIGN KEY (tenant_id, prompt_version_id) REFERENCES agent_prompt_versions (tenant_id, id),
            FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id) ON DELETE CASCADE,
            FOREIGN KEY (tenant_id, inbound_message_id) REFERENCES messages (tenant_id, id) ON DELETE CASCADE
        )""")
    op.execute("CREATE INDEX ON agent_runs (tenant_id, conversation_id, created_at)")
    op.execute("CREATE INDEX ON agent_runs (created_at) WHERE status = 'pending'")
    op.execute("""
        CREATE TABLE llm_usage (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            run_id uuid REFERENCES agent_runs(id) ON DELETE SET NULL,
            attempt integer NOT NULL DEFAULT 1,
            agent_id uuid,
            prompt_version_id uuid,
            conversation_id uuid,
            provider varchar(30) NOT NULL,
            model varchar(100) NOT NULL,
            input_tokens integer NOT NULL DEFAULT 0,
            output_tokens integer NOT NULL DEFAULT 0,
            latency_ms integer NOT NULL DEFAULT 0,
            error_code varchar(60),
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (run_id, attempt)
        )""")
    op.execute("CREATE INDEX ON llm_usage (tenant_id, created_at)")

    for table, privileges in GRANTS.items():
        op.execute(f"REVOKE ALL ON {table} FROM waflow_app")
        op.execute(f"GRANT {privileges} ON {table} TO waflow_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant ON {table} USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})")

    op.execute("CREATE POLICY operators ON agent_runs FOR SELECT TO waflow_owner USING (true)")
    _functions(_EVENTS_AND_MESSAGES + _RUNS, _EVENT_AND_OUTBOUND_COUNTS + _RUN_COUNTS)


def downgrade() -> None:
    _functions(_EVENTS_AND_MESSAGES, _EVENT_AND_OUTBOUND_COUNTS)
    op.execute("DROP TABLE llm_usage, agent_runs, agent_prompt_versions, agents")
