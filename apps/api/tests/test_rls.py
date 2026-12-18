"""Row-level security, seen through the role the application really uses."""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.context import tenant_session
from app.core.db import SessionLocal, set_context

TENANT_TABLES = ("tenant_users", "tenant_settings", "audit_logs")


def count(db, sql, **values):
    return db.execute(text(sql), values).scalar()


@pytest.mark.parametrize("table", TENANT_TABLES)
def test_a_tenant_sees_only_its_own_rows(two_tenants, table):
    a, b = two_tenants["a"][0], two_tenants["b"][0]
    with SessionLocal() as db:
        set_context(db, tenant_id=a)

        assert count(db, f"select count(*) from {table}") == 1
        assert count(db, f"select count(*) from {table} where tenant_id = :t", t=b) == 0


@pytest.mark.parametrize("table", TENANT_TABLES)
def test_without_a_tenant_nothing_is_visible(two_tenants, table):
    with SessionLocal() as db:
        assert count(db, f"select count(*) from {table}") == 0


@pytest.mark.parametrize("statement", ["update {} set tenant_id = tenant_id", "delete from {}"])
@pytest.mark.parametrize("table", ["tenant_users", "tenant_settings"])
def test_another_tenants_rows_cannot_be_changed(two_tenants, table, statement):
    a, b = two_tenants["a"][0], two_tenants["b"][0]
    with SessionLocal() as db:
        set_context(db, tenant_id=a)
        result = db.execute(text(statement.format(table) + " where tenant_id = :t"), {"t": b})

        assert result.rowcount == 0  # type: ignore[attr-defined]


def test_a_row_cannot_be_written_into_another_tenant(two_tenants):
    a, b = two_tenants["a"][0], two_tenants["b"][0]
    with SessionLocal() as db:
        set_context(db, tenant_id=a)
        with pytest.raises(ProgrammingError, match="row-level security"):
            db.execute(
                text("insert into tenant_settings (tenant_id, setting_key, setting_value) values (:t, 'x', '1')"),
                {"t": b},
            )


def test_the_context_survives_a_commit_in_the_same_session(two_tenants):
    with SessionLocal() as db:
        set_context(db, tenant_id=two_tenants["a"][0])
        db.commit()

        assert count(db, "select count(*) from tenant_users") == 1


@pytest.mark.parametrize("ending", ["commit", "failure"])
def test_a_pooled_connection_keeps_no_tenant(two_tenants, ending):
    engine = create_engine(settings.database_url, pool_size=1, max_overflow=0)
    try:
        with Session(engine) as db:
            set_context(db, tenant_id=two_tenants["a"][0])
            backend = count(db, "select pg_backend_pid()")
            if ending == "commit":
                db.commit()
            else:
                with pytest.raises(ProgrammingError):
                    db.execute(text("select * from no_such_table"))
        with Session(engine) as db:
            assert count(db, "select pg_backend_pid()") == backend
            assert not count(db, "select current_setting('app.tenant_id', true)")
            assert count(db, "select count(*) from tenant_users") == 0
    finally:
        engine.dispose()


def test_a_worker_is_scoped_by_tenant_session(two_tenants):
    tenant_id = two_tenants["b"][0]
    with tenant_session(tenant_id, actor_type="worker") as context:
        assert context.tenant_id == tenant_id
        assert context.actor_type == "worker"
        assert count(context.db, "select setting_value #>> '{}' from tenant_settings") == "b"


def test_every_tenant_table_has_forced_row_security(migrated, owner_engine):
    with owner_engine.connect() as connection:
        unprotected = connection.execute(
            text("""
                select c.relname from pg_class c
                join pg_attribute a on a.attrelid = c.oid and a.attname = 'tenant_id' and not a.attisdropped
                where c.relkind = 'r' and c.relnamespace = 'public'::regnamespace
                  and not (c.relrowsecurity and c.relforcerowsecurity)
            """)
        ).scalars()

        # Looked up by token before any tenant is known.
        assert set(unprotected) == {"email_tokens"}


@pytest.mark.parametrize(
    "statement",
    [
        "insert into platform_admins (user_id) values (gen_random_uuid())",
        "update audit_logs set action = 'x'",
        "delete from audit_logs",
    ],
)
def test_the_app_role_cannot_touch_protected_tables(two_tenants, statement):
    with SessionLocal() as db:
        with pytest.raises(ProgrammingError, match="permission denied"):
            db.execute(text(statement))
