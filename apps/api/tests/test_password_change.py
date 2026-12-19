import pytest
from conftest import PASSWORD
from sqlalchemy import text

from app import cli

AUTH = "/api/v1/auth"
NEW = "my own new passphrase"


def flag(owner_engine, email="asha@example.com"):
    with owner_engine.begin() as connection:
        connection.execute(text("update users set must_change_password = true where email = :e"), {"e": email})


@pytest.fixture
def temporary(client, register, login, owner_engine):
    register()
    flag(owner_engine)
    login()


def change(client, current=PASSWORD, new=NEW):
    return client.post(f"{AUTH}/change-password", json={"current_password": current, "new_password": new})


def test_a_temporary_password_opens_nothing_but_the_account(client, temporary):
    assert client.get(f"{AUTH}/me").json()["must_change_password"] is True
    for path in ("/api/v1/tenant", "/api/v1/conversations", "/api/v1/agents"):
        response = client.get(path)
        assert (response.status_code, response.json()["code"]) == (403, "password_change_required")


def test_a_temporary_password_does_not_open_super_admin_routes(client, register, login, owner_engine):
    register()
    cli.main(["grant-platform-admin", "asha@example.com"])
    flag(owner_engine)
    login()

    response = client.get("/api/v1/platform/tenants")

    assert (response.status_code, response.json()["code"]) == (403, "password_change_required")


def test_changing_it_opens_the_workspace_and_ends_other_sessions(client, temporary, login):
    other = client.cookies.get("waflow_access")
    login()

    assert change(client).status_code == 204

    assert client.get("/api/v1/tenant").status_code == 200
    assert client.get(f"{AUTH}/me").json()["must_change_password"] is False
    client.cookies.clear()
    client.cookies.set("waflow_access", other)
    assert client.get(f"{AUTH}/me").status_code == 401
    login(password=NEW)


def test_the_current_password_is_needed_and_guessing_is_limited(client, temporary):
    codes = [change(client, current="wrong password").status_code for _ in range(5)]

    assert codes == [401] * 5
    assert change(client).status_code == 429


@pytest.mark.parametrize("new", [PASSWORD, "short"])
def test_the_new_password_must_be_different_and_long_enough(client, temporary, new):
    response = change(client, new=new)

    assert response.status_code == 422
    assert new not in response.text


def test_an_emailed_reset_also_clears_the_flag(client, temporary, outbox):
    client.post(f"{AUTH}/forgot-password", json={"email": "asha@example.com"})
    token = outbox[-1][2].split("token=")[1].split()[0]

    client.post(f"{AUTH}/reset-password", json={"token": token, "password": NEW})
    client.cookies.clear()
    client.post(f"{AUTH}/login", json={"email": "asha@example.com", "password": NEW})

    assert client.get("/api/v1/tenant").status_code == 200
