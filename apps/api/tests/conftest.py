import uuid

import pytest
import redis
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.core.config import settings

TABLES = "audit_logs, email_tokens, auth_sessions, platform_admins, tenant_settings, tenant_users, users, tenants"


@pytest.fixture(scope="session")
def alembic_config():
    # The tests downgrade and truncate, so never anywhere but a test database.
    assert settings.owner_database_url and settings.owner_database_url.endswith("_test")
    return Config("alembic.ini")


@pytest.fixture
def migrated(alembic_config):
    command.upgrade(alembic_config, "head")


@pytest.fixture(scope="session")
def owner_engine():
    engine = create_engine(settings.owner_database_url)  # type: ignore[arg-type]
    yield engine
    engine.dispose()


@pytest.fixture
def clean(migrated, owner_engine):
    with owner_engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {TABLES}"))
    redis.Redis.from_url(settings.redis_url).flushdb()


@pytest.fixture
def two_tenants(clean):
    """Tenants A and B, each with an owner, a setting and an audit row."""
    from app.core.db import SessionLocal, set_context
    from app.models.tables import AuditLog, Tenant, TenantSetting, TenantUser, User

    ids = {}
    for name in ("a", "b"):
        tenant_id, user_id = uuid.uuid4(), uuid.uuid4()
        with SessionLocal() as db, db.begin():
            db.add(Tenant(id=tenant_id, name=name, slug=name, industry="salon"))
            db.add(User(id=user_id, email=f"{name}@example.com", password_hash="x", full_name=name))
            db.flush()
            set_context(db, tenant_id=tenant_id)
            db.add(TenantUser(tenant_id=tenant_id, user_id=user_id, role="owner"))
            db.add(TenantSetting(tenant_id=tenant_id, setting_key="greeting", setting_value=name))
            db.add(AuditLog(tenant_id=tenant_id, actor_type="user", actor_id=user_id, action="seed"))
        ids[name] = (tenant_id, user_id)
    return ids
