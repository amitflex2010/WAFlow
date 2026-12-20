"""One login belongs to one business.

The unique index is the rule; it replaces the plain index on the same column.

Revision ID: 0012
Revises: 0011
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Fails, changing nothing, if some email is already in two businesses: remove one membership first.
    op.execute("CREATE UNIQUE INDEX tenant_users_one_business ON tenant_users (user_id)")
    op.execute("DROP INDEX tenant_users_user_id_idx")


def downgrade() -> None:
    op.execute("CREATE INDEX tenant_users_user_id_idx ON tenant_users (user_id)")
    op.execute("DROP INDEX tenant_users_one_business")
