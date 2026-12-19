"""Plans, subscriptions, recorded payments and the count of AI conversations.

Revision ID: 0009
Revises: 0008
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
OWN = {
    "subscriptions": "SELECT, INSERT, UPDATE",
    "payments": "SELECT, INSERT, UPDATE",
    "usage_periods": "SELECT, INSERT, UPDATE",
    "counted_conversations": "SELECT, INSERT",
}


def upgrade() -> None:
    op.execute("""
        CREATE TABLE subscription_plans (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            code varchar(40) NOT NULL UNIQUE,
            name varchar(100) NOT NULL,
            price_minor_units integer NOT NULL CHECK (price_minor_units >= 0),
            currency varchar(3) NOT NULL DEFAULT 'INR',
            billing_interval varchar(10) NOT NULL DEFAULT 'month',
            entitlements jsonb NOT NULL DEFAULT '{}',
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("""
        INSERT INTO subscription_plans (code, name, price_minor_units, entitlements) VALUES
        ('starter', 'Starter', 299900, '{"included_ai_conversations": 500, "max_agents": 1}'),
        ('growth', 'Growth', 599900, '{"included_ai_conversations": 2000, "max_agents": 2}'),
        ('business', 'Business', 1199900, '{"included_ai_conversations": 5000, "max_agents": 5}')""")
    op.execute("REVOKE ALL ON subscription_plans FROM waflow_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON subscription_plans TO waflow_app")

    op.execute("""
        CREATE TABLE subscriptions (
            tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
            plan_id uuid NOT NULL REFERENCES subscription_plans(id),
            provider varchar(20) NOT NULL DEFAULT 'manual',
            status varchar(20) NOT NULL CHECK (status IN ('active', 'cancelled')),
            current_period_start timestamptz NOT NULL,
            current_period_end timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE SEQUENCE receipt_numbers")
    op.execute("GRANT USAGE ON SEQUENCE receipt_numbers TO waflow_app")
    op.execute("""
        CREATE TABLE payments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            plan_id uuid NOT NULL REFERENCES subscription_plans(id),
            receipt_number bigint NOT NULL DEFAULT nextval('receipt_numbers'),
            amount_minor_units bigint NOT NULL CHECK (amount_minor_units >= 0),
            currency varchar(3) NOT NULL,
            months integer NOT NULL CHECK (months > 0),
            method varchar(20) NOT NULL,
            reference varchar(100) NOT NULL,
            status varchar(20) NOT NULL DEFAULT 'paid' CHECK (status IN ('paid', 'refunded')),
            paid_at timestamptz NOT NULL DEFAULT now(),
            refunded_at timestamptz,
            UNIQUE (tenant_id, reference)
        )""")
    op.execute("""
        CREATE TABLE usage_periods (
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            period_start timestamptz NOT NULL,
            used integer NOT NULL DEFAULT 0,
            warned_percent integer NOT NULL DEFAULT 0,
            PRIMARY KEY (tenant_id, period_start)
        )""")
    op.execute("""
        CREATE TABLE counted_conversations (
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            period_start timestamptz NOT NULL,
            conversation_id uuid NOT NULL,
            PRIMARY KEY (tenant_id, period_start, conversation_id)
        )""")
    for table, privileges in OWN.items():
        op.execute(f"REVOKE ALL ON {table} FROM waflow_app")
        op.execute(f"GRANT {privileges} ON {table} TO waflow_app")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant ON {table} USING (tenant_id = {TENANT}) WITH CHECK (tenant_id = {TENANT})")


def downgrade() -> None:
    op.execute("DROP TABLE counted_conversations, usage_periods, payments, subscriptions, subscription_plans")
    op.execute("DROP SEQUENCE receipt_numbers")
