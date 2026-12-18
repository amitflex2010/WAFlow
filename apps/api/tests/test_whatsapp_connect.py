import pytest
from sqlalchemy import text

from app import cli
from app.core.context import tenant_session
from app.integrations import secrets
from app.integrations.meta_whatsapp.client import MetaError
from app.services import whatsapp


def rows(context, sql):
    return context.db.execute(text(sql)).all()


def connect(tenant_id, number="555", token="EAAG-token"):
    with tenant_session(tenant_id, "system") as context:
        return whatsapp.connect(context, "900", number, token).id


def test_the_number_is_checked_with_meta_and_the_token_kept_only_as_a_reference(two_tenants, meta):
    tenant = two_tenants["a"][0]

    connect(tenant)

    assert meta.requests[0].headers["Authorization"] == "Bearer EAAG-token"
    with tenant_session(tenant, "system") as context:
        account = rows(context, "select * from whatsapp_accounts")[0]
        assert (account.display_phone_number, account.business_name, account.connection_status) == (
            "+1 555 0100",
            "Asha Salon",
            "connected",
        )
        assert secrets.read(context, account.access_token_secret_ref) == "EAAG-token"
        assert "EAAG" not in str(rows(context, "select * from whatsapp_accounts")) + str(
            rows(context, "select * from audit_logs")
        )
        assert ("whatsapp.connected",) in rows(context, "select action from audit_logs")


def test_a_token_meta_rejects_stores_nothing(two_tenants, meta):
    meta.error = (401, 190)
    tenant = two_tenants["a"][0]

    with pytest.raises(MetaError):
        connect(tenant)

    with tenant_session(tenant, "system") as context:
        assert rows(context, "select * from whatsapp_accounts") == []
        assert rows(context, "select * from secrets") == []


def test_connecting_again_replaces_the_token(two_tenants, meta):
    tenant = two_tenants["a"][0]

    first = connect(tenant, token="old")
    second = connect(tenant, token="new")

    assert first == second
    with tenant_session(tenant, "system") as context:
        ref = rows(context, "select access_token_secret_ref from whatsapp_accounts")[0][0]
        assert secrets.read(context, ref) == "new"
        assert len(rows(context, "select * from secrets")) == 1


def test_a_number_live_in_another_business_is_refused(two_tenants, meta):
    connect(two_tenants["a"][0])

    with pytest.raises(whatsapp.NumberInUse):
        connect(two_tenants["b"][0])


def test_the_command_takes_the_token_from_the_environment(client, register, meta, monkeypatch, capsys):
    register()
    monkeypatch.setenv("META_ACCESS_TOKEN", "EAAG-from-env")

    cli.main(["connect-whatsapp", "asha-salon", "--waba-id", "900", "--phone-number-id", "555"])

    assert meta.requests[0].headers["Authorization"] == "Bearer EAAG-from-env"
    assert "EAAG" not in capsys.readouterr().out


def test_the_command_refuses_an_unknown_business(clean, meta, monkeypatch):
    monkeypatch.setenv("META_ACCESS_TOKEN", "t")

    with pytest.raises(SystemExit, match="No business"):
        cli.main(["connect-whatsapp", "nobody", "--waba-id", "900", "--phone-number-id", "555"])


def test_losing_a_race_for_a_number_is_reported_the_same_way(two_tenants, meta, monkeypatch):
    connect(two_tenants["a"][0])
    # As if the other business connected between our check and our write.
    monkeypatch.setattr(whatsapp, "_live_owner", lambda context, number: None)

    with pytest.raises(whatsapp.NumberInUse):
        connect(two_tenants["b"][0])
