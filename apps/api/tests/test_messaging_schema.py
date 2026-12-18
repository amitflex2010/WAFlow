import pytest
from sqlalchemy import text

from app.core.db import SessionLocal, set_context

TABLES = ("contacts", "conversations", "messages", "message_delivery_events")


def add_outbound(tenant_id, status="queued", age="5 minutes"):
    with SessionLocal() as db, db.begin():
        set_context(db, tenant_id=tenant_id)
        contact = db.execute(
            text("insert into contacts (tenant_id, phone_e164) values (:t, '+911111111111') returning id"),
            {"t": tenant_id},
        ).scalar()
        conversation = db.execute(
            text("insert into conversations (tenant_id, contact_id) values (:t, :c) returning id"),
            {"t": tenant_id, "c": contact},
        ).scalar()
        db.execute(
            text(
                "insert into messages (tenant_id, conversation_id, direction, message_type, source,"
                " provider_status, updated_at)"
                f" values (:t, :c, 'outbound', 'text', 'human', :s, now() - interval '{age}')"
            ),
            {"t": tenant_id, "c": conversation, "s": status},
        )
    return conversation


@pytest.mark.parametrize("table", TABLES)
def test_messaging_tables_force_row_level_security(migrated, owner_engine, table):
    with owner_engine.connect() as connection:
        flags = connection.execute(
            text("select relrowsecurity, relforcerowsecurity from pg_class where relname = :t"), {"t": table}
        ).one()
    assert tuple(flags) == (True, True)


def test_pending_work_crosses_tenants_without_a_context(two_tenants):
    a = add_outbound(two_tenants["a"][0])
    b = add_outbound(two_tenants["b"][0], "sending")

    with SessionLocal() as db:
        rows = db.execute(text("select kind, id, tenant_id from pending_work(interval '1 minute')")).all()
        assert db.execute(text("select count(*) from messages")).scalar() == 0

    assert {(r.kind, r.id, r.tenant_id) for r in rows} == {
        ("conversation", a, two_tenants["a"][0]),
        ("conversation", b, two_tenants["b"][0]),
    }


def test_fresh_and_finished_work_is_left_alone(two_tenants):
    add_outbound(two_tenants["a"][0], "queued", age="0 seconds")
    add_outbound(two_tenants["b"][0], "sent")

    with SessionLocal() as db:
        assert db.execute(text("select count(*) from pending_work(interval '1 minute')")).scalar() == 0
