"""What the assistant could not answer, and evaluation sets with their runs.

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
OWN = {
    "eval_cases": "SELECT, INSERT, DELETE",
    "eval_runs": "SELECT, INSERT, UPDATE",
    "eval_results": "SELECT, INSERT, UPDATE",
}
EXPECTED = "('answer', 'clarify', 'decline', 'dont_know', 'handoff')"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE agent_runs
            ADD COLUMN knowledge varchar(20),
            ADD COLUMN unanswered_dismissed_at timestamptz""")
    op.execute("ALTER TABLE llm_usage ADD COLUMN eval_run_id uuid")
    op.execute(f"""
        CREATE TABLE eval_cases (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            question text NOT NULL,
            expected varchar(12) NOT NULL CHECK (expected IN {EXPECTED}),
            expected_document varchar(300),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )""")
    op.execute("""
        CREATE TABLE eval_runs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            agent_id uuid NOT NULL,
            prompt_version_id uuid NOT NULL,
            model varchar(100) NOT NULL,
            top_k integer NOT NULL,
            status varchar(10) NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'failed')),
            created_by uuid,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            finished_at timestamptz,
            UNIQUE (tenant_id, id)
        )""")
    op.execute("CREATE UNIQUE INDEX eval_runs_one_running ON eval_runs (tenant_id) WHERE status = 'running'")
    op.execute("""
        CREATE TABLE eval_results (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            run_id uuid NOT NULL,
            position integer NOT NULL,
            question text NOT NULL,
            expected varchar(12) NOT NULL,
            expected_document varchar(300),
            status varchar(10) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'failed')),
            reply text,
            action varchar(30),
            intent varchar(30),
            knowledge varchar(20),
            excerpts jsonb NOT NULL DEFAULT '[]',
            verdict varchar(12),
            verdict_reason text,
            override varchar(12),
            input_tokens integer NOT NULL DEFAULT 0,
            output_tokens integer NOT NULL DEFAULT 0,
            latency_ms integer,
            error_code varchar(60),
            UNIQUE (run_id, position),
            FOREIGN KEY (tenant_id, run_id) REFERENCES eval_runs (tenant_id, id) ON DELETE CASCADE
        )""")
    for table, privileges in OWN.items():
        op.execute(f"REVOKE ALL ON {table} FROM waflow_app")
        op.execute(f"GRANT {privileges} ON {table} TO waflow_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant ON {table} USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})")


def downgrade() -> None:
    op.execute("DROP TABLE eval_results, eval_runs, eval_cases")
    op.execute("ALTER TABLE llm_usage DROP COLUMN eval_run_id")
    op.execute("ALTER TABLE agent_runs DROP COLUMN knowledge, DROP COLUMN unanswered_dismissed_at")
