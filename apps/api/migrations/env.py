"""Migrations run as the owner role, never as the application role."""

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import settings

if not settings.owner_database_url:
    raise RuntimeError("OWNER_DATABASE_URL is not set")

engine = create_engine(settings.owner_database_url, poolclass=pool.NullPool)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
