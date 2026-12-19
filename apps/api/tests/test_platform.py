import pytest
from conftest import PASSWORD
from sqlalchemy import text

from app import cli

PLATFORM = "/api/v1/platform"


@pytest.fixture
def admin(client, register, login):
    """A platform administrator who belongs to no business."""
    register("shop@example.com", "Shop")
    register("root@example.com", "Temporary")
    cli.main(["grant-platform-admin", "root@example.com"])
    with cli.owner_session() as db:
        db.execute(text("update tenants set status = 'deleted' where name = 'Temporary'"))
        db.commit()
    login("root@example.com")


def shop(client):
    return next(t for t in client.get(f"{PLATFORM}/tenants").json() if t["name"] == "Shop")


def test_a_business_owner_is_not_a_platform_admin(client, register, login):
    register()
    login()

    assert client.get(f"{PLATFORM}/tenants").status_code == 403


def test_an_admin_sees_every_business_but_is_not_a_member_of_any(client, admin):
    assert {t["name"] for t in client.get(f"{PLATFORM}/tenants").json()} == {"Shop", "Temporary"}
    assert client.get("/api/v1/tenant").status_code == 403
    assert client.get("/api/v1/auth/me").json()["is_platform_admin"] is True


def test_an_admin_suspends_and_reactivates_a_business(client, admin, login):
    tenant = shop(client)["id"]
    url = f"{PLATFORM}/tenants/{tenant}/status"

    assert client.patch(url, json={"status": "suspended", "reason": "unpaid"}).status_code == 200
    assert client.get(f"{PLATFORM}/tenants/{tenant}").json()["status"] == "suspended"
    assert client.patch(url, json={"status": "active", "reason": "paid"}).status_code == 200

    login("shop@example.com")
    log = client.get("/api/v1/tenant/audit-logs").json()
    changes = [e["detail"] for e in log if e["action"] == "platform.tenant_status_changed"]
    assert {(c["before"], c["after"], c["reason"]) for c in changes} == {
        ("active", "suspended", "unpaid"),
        ("suspended", "active", "paid"),
    }


@pytest.mark.parametrize("body", [{"status": "gone", "reason": "x"}, {"status": "suspended", "reason": " "}])
def test_a_status_change_needs_a_known_status_and_a_reason(client, admin, body):
    assert client.patch(f"{PLATFORM}/tenants/{shop(client)['id']}/status", json=body).status_code == 422


def test_an_unknown_business_is_not_found(client, admin):
    assert client.get(f"{PLATFORM}/tenants/00000000-0000-0000-0000-000000000000").status_code == 404


def test_the_command_grants_revokes_and_audits(client, register, owner_engine):
    register("root@example.com")

    cli.main(["grant-platform-admin", "ROOT@example.com "])
    cli.main(["revoke-platform-admin", "root@example.com"])

    with owner_engine.connect() as connection:
        assert connection.execute(text("select count(*) from platform_admins")).scalar() == 0
        actions = set(connection.execute(text("select action from audit_logs")).scalars())
    assert actions >= {"platform.admin_granted", "platform.admin_revoked"}
    assert (
        client.post("/api/v1/auth/login", json={"email": "root@example.com", "password": PASSWORD}).status_code == 204
    )


def test_the_command_refuses_an_unknown_address(clean):
    with pytest.raises(SystemExit, match="No account"):
        cli.main(["grant-platform-admin", "nobody@example.com"])


def test_the_command_makes_the_first_super_admin(client, monkeypatch, owner_engine):
    monkeypatch.setattr("getpass.getpass", lambda prompt: PASSWORD)

    cli.main(["create-super-admin", " Root@Example.com", "Root Person"])

    body = {"email": "root@example.com", "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=body).status_code == 204
    me = client.get("/api/v1/auth/me").json()
    assert (me["is_platform_admin"], me["memberships"]) == (True, [])
    with pytest.raises(SystemExit, match="already"):
        cli.main(["create-super-admin", "root@example.com", "Again"])
    with owner_engine.connect() as connection:
        assert connection.execute(text("select count(*) from platform_admins")).scalar() == 1


def test_the_command_refuses_a_short_password(clean, monkeypatch):
    monkeypatch.setattr("getpass.getpass", lambda prompt: "short")

    with pytest.raises(SystemExit, match="10 to 128"):
        cli.main(["create-super-admin", "root@example.com", "Root"])
