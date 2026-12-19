import pytest
from conftest import PASSWORD
from sqlalchemy import text

from app import cli
from app.core.context import tenant_session

PLATFORM = "/api/v1/platform"
TEMPORARY = "temporary passphrase"
TOKEN = "meta-token-for-shop"
NUMBER = {"waba_id": "900", "phone_number_id": "111", "access_token": TOKEN}


def new_tenant(name="Corner Shop", email="owner@shop.example", **changes):
    admin = {"full_name": "Owner", "email": email, "password": TEMPORARY}
    return {"name": name, "timezone": "Asia/Kolkata", "admin": admin} | changes


@pytest.fixture
def admin(client, register, login, meta):
    register("root@example.com", "Platform")
    cli.main(["grant-platform-admin", "root@example.com"])
    login("root@example.com")


def create(client, **changes):
    response = client.post(f"{PLATFORM}/tenants", json=new_tenant(**changes))
    assert response.status_code == 201, response.text
    return response.json()


def scalar(owner_engine, statement):
    with owner_engine.connect() as connection:
        return connection.execute(text(statement)).scalar()


def test_a_new_tenant_has_an_admin_and_a_connected_number(client, admin, login):
    created = create(client, whatsapp=NUMBER)

    assert created["whatsapp_error"] is None
    assert created["admin"] == {"full_name": "Owner", "email": "owner@shop.example", "must_change_password": True}
    assert created["whatsapp"]["connection_status"] == "connected"
    assert created["whatsapp"]["phone_number_id"] == "111"
    listed = next(t for t in client.get(f"{PLATFORM}/tenants").json() if t["id"] == created["id"])
    assert listed["whatsapp"] == created["whatsapp"] and listed["admin"] == created["admin"]

    login("owner@shop.example", TEMPORARY)
    me = client.get("/api/v1/auth/me").json()
    assert (me["must_change_password"], me["active_tenant_id"]) == (True, created["id"])
    assert [m["role"] for m in me["memberships"]] == ["owner"]


def test_whatsapp_can_be_left_for_later(client, admin, meta):
    created = create(client)

    assert (created["whatsapp"], created["whatsapp_error"]) == (None, None)
    assert meta.requests == []
    connected = client.put(f"{PLATFORM}/tenants/{created['id']}/whatsapp", json=NUMBER)
    assert connected.json()["whatsapp"]["phone_number_id"] == "111"


def test_a_rejected_token_leaves_one_tenant_to_correct(client, admin, meta, owner_engine):
    meta.error = (401, 190)

    created = create(client, whatsapp=NUMBER)

    assert created["whatsapp"] is None
    assert "token" in created["whatsapp_error"]
    meta.error = None
    url = f"{PLATFORM}/tenants/{created['id']}/whatsapp"
    assert client.put(url, json=NUMBER).status_code == 200
    assert scalar(owner_engine, "select count(*) from tenants where name = 'Corner Shop'") == 1
    assert scalar(owner_engine, "select count(*) from whatsapp_accounts") == 1


def test_a_number_belongs_to_one_tenant(client, admin):
    create(client, whatsapp=NUMBER)
    other = create(client, name="Other", email="other@example.com")

    response = client.put(f"{PLATFORM}/tenants/{other['id']}/whatsapp", json=NUMBER)

    assert (response.status_code, response.json()["code"]) == (409, "number_in_use")


def test_replacing_the_number_disconnects_the_old_one(client, admin, owner_engine):
    created = create(client, whatsapp=NUMBER)

    changed = client.put(f"{PLATFORM}/tenants/{created['id']}/whatsapp", json=NUMBER | {"phone_number_id": "222"})

    assert changed.json()["whatsapp"]["phone_number_id"] == "222"
    assert scalar(owner_engine, "select count(*) from whatsapp_accounts where connection_status = 'connected'") == 1
    with tenant_session(created["id"], "system") as context:
        assert context.db.execute(text("select count(*) from secrets")).scalar() == 1


def test_an_email_with_an_account_makes_no_tenant(client, admin, owner_engine):
    response = client.post(f"{PLATFORM}/tenants", json=new_tenant(email="root@example.com"))

    assert (response.status_code, response.json()["code"]) == (409, "email_taken")
    assert scalar(owner_engine, "select count(*) from tenants") == 1


def test_resetting_the_temporary_password_signs_the_admin_out(client, admin, login):
    created = create(client)
    login("owner@shop.example", TEMPORARY)
    theirs = client.cookies.get("waflow_access")
    login("root@example.com")

    url = f"{PLATFORM}/tenants/{created['id']}/admin-password"
    assert client.post(url, json={"password": "another temporary one"}).status_code == 204

    client.cookies.clear()
    client.cookies.set("waflow_access", theirs)
    assert client.get("/api/v1/auth/me").status_code == 401
    login("owner@shop.example", "another temporary one")
    assert client.get("/api/v1/auth/me").json()["must_change_password"] is True


def test_a_super_admins_password_cannot_be_reset_this_way(client, admin, owner_engine):
    own = scalar(owner_engine, "select id from tenants where name = 'Platform'")

    response = client.post(f"{PLATFORM}/tenants/{own}/admin-password", json={"password": TEMPORARY})

    assert (response.status_code, response.json()["code"]) == (409, "is_super_admin")


@pytest.mark.parametrize(
    "method, path, body",
    [
        ("GET", "/tenants", None),
        ("GET", "/tenants/{id}", None),
        ("POST", "/tenants", new_tenant()),
        ("PUT", "/tenants/{id}/whatsapp", NUMBER),
        ("POST", "/tenants/{id}/admin-password", {"password": TEMPORARY}),
    ],
)
def test_only_the_super_admin_may(client, register, login, meta, method, path, body):
    tenant = register()
    url = PLATFORM + path.format(id=tenant["tenant_id"])

    assert client.request(method, url, json=body).status_code == 401
    login()
    assert client.request(method, url, json=body).status_code == 403
    assert meta.requests == []


def test_secrets_are_not_returned_or_audited(client, admin, meta, owner_engine):
    response = client.post(f"{PLATFORM}/tenants", json=new_tenant(whatsapp=NUMBER))
    listed = client.get(f"{PLATFORM}/tenants")
    trail = scalar(owner_engine, "select string_agg(metadata::text || action, ' ') from audit_logs")

    for secret in (TOKEN, TEMPORARY, PASSWORD):
        assert secret not in response.text + listed.text + trail
    assert "platform.tenant_created" in trail


@pytest.mark.parametrize(
    "change",
    [
        {"name": " "},
        {"timezone": "Mars/Base"},
        {"admin": {"full_name": "O", "email": "o@example.com", "password": "shortpw"}},
        {"whatsapp": NUMBER | {"phone_number_id": "12/../3"}},
        {"whatsapp": NUMBER | {"access_token": "has a space " + TOKEN}},
    ],
)
def test_bad_input_is_refused_without_repeating_it(client, admin, change, owner_engine):
    response = client.post(f"{PLATFORM}/tenants", json=new_tenant() | change)

    assert response.status_code == 422
    assert "shortpw" not in response.text and TOKEN not in response.text
    assert scalar(owner_engine, "select count(*) from tenants") == 1


def test_the_trail_names_the_super_admin_as_the_creator(client, admin, owner_engine):
    create(client)

    root = scalar(owner_engine, "select id from users where email = 'root@example.com'")
    actor = scalar(
        owner_engine,
        "select actor_id from audit_logs a join tenants t on t.id = a.tenant_id "
        "where a.action = 'tenant.created' and t.name = 'Corner Shop'",
    )
    assert actor == root
