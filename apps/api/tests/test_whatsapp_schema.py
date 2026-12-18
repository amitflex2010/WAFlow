import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.db import SessionLocal, set_context


def add_account(tenant_id, number, status="connected"):
    with SessionLocal() as db, db.begin():
        set_context(db, tenant_id=tenant_id)
        db.execute(
            text(
                "insert into whatsapp_accounts (tenant_id, waba_id, phone_number_id, display_phone_number,"
                " business_name, access_token_secret_ref, connection_status)"
                " values (:t, 'w', :n, '+1', 'B', 'local:x', :s)"
            ),
            {"t": tenant_id, "n": number, "s": status},
        )


def owner_of(number):
    with SessionLocal() as db:
        return db.execute(text("select whatsapp_tenant(:n)"), {"n": number}).scalar()


def test_a_number_resolves_to_its_tenant_without_a_context(two_tenants):
    add_account(two_tenants["a"][0], "111")

    assert owner_of("111") == two_tenants["a"][0]
    assert owner_of("999") is None


def test_a_disconnected_number_resolves_to_nobody_and_can_move(two_tenants):
    add_account(two_tenants["a"][0], "111", "disconnected")
    assert owner_of("111") is None

    add_account(two_tenants["b"][0], "111")

    assert owner_of("111") == two_tenants["b"][0]


def test_two_live_accounts_cannot_share_a_number(two_tenants):
    add_account(two_tenants["a"][0], "111")

    with pytest.raises(IntegrityError):
        add_account(two_tenants["b"][0], "111", "token_invalid")


def test_another_tenants_account_is_invisible(two_tenants):
    add_account(two_tenants["a"][0], "111")
    with SessionLocal() as db:
        set_context(db, tenant_id=two_tenants["b"][0])

        assert db.execute(text("select count(*) from whatsapp_accounts")).scalar() == 0
