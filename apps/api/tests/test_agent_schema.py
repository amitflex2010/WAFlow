import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.core.db import SessionLocal, set_context

TABLES = ("agents", "agent_prompt_versions", "agent_runs", "llm_usage")


@pytest.mark.parametrize("table", TABLES)
def test_agent_tables_force_row_level_security(migrated, owner_engine, table):
    with owner_engine.connect() as connection:
        flags = connection.execute(
            text("select relrowsecurity, relforcerowsecurity from pg_class where relname = :t"), {"t": table}
        ).one()
    assert tuple(flags) == (True, True)


def agent(tenant_id, status="active"):
    with SessionLocal() as db, db.begin():
        set_context(db, tenant_id=tenant_id)
        return db.execute(
            text("insert into agents (tenant_id, name, status) values (:t, 'A', :s) returning id"),
            {"t": tenant_id, "s": status},
        ).scalar()


def test_one_active_agent_per_business(two_tenants):
    agent(two_tenants["a"][0])
    agent(two_tenants["b"][0])
    agent(two_tenants["a"][0], "draft")

    with pytest.raises(IntegrityError):
        agent(two_tenants["a"][0])


def test_prompt_versions_cannot_be_changed(two_tenants):
    tenant_id = two_tenants["a"][0]
    agent_id = agent(tenant_id)
    with SessionLocal() as db, db.begin():
        set_context(db, tenant_id=tenant_id)
        db.execute(
            text(
                "insert into agent_prompt_versions (tenant_id, agent_id, version, system_prompt)"
                " values (:t, :a, 1, 'Be kind.')"
            ),
            {"t": tenant_id, "a": agent_id},
        )

    with pytest.raises(ProgrammingError, match="permission denied"), SessionLocal() as db:
        set_context(db, tenant_id=tenant_id)
        db.execute(text("update agent_prompt_versions set system_prompt = 'x'"))
