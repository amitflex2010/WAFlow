import re

import pytest
from conftest import PASSWORD, registration
from sqlalchemy import text

AUTH = "/api/v1/auth"


def cookie(client, name):
    return next((c.value for c in client.cookies.jar if c.name == name), None)


def use_only_refresh(client, value):
    client.cookies.clear()
    client.cookies.set("waflow_refresh", value)


def sql(owner_engine, statement):
    with owner_engine.begin() as connection:
        return connection.execute(text(statement))


def actions(owner_engine):
    with owner_engine.connect() as connection:
        return set(connection.execute(text("select action from audit_logs")).scalars())


def test_registering_signs_in_as_owner_of_a_new_business(client):
    response = client.post(f"{AUTH}/register", json=registration(email="  Asha@Example.com "))

    assert response.status_code == 201
    me = client.get(f"{AUTH}/me").json()
    assert me["user"]["email"] == "asha@example.com"
    assert me["active_tenant_id"] == response.json()["tenant_id"]
    assert [(m["name"], m["role"], m["status"]) for m in me["memberships"]] == [("Asha Salon", "owner", "active")]
    assert "members.manage" in me["permissions"]
    assert me["is_platform_admin"] is False


def test_the_cookies_are_hidden_from_scripts_and_the_refresh_cookie_is_scoped(client):
    response = client.post(f"{AUTH}/register", json=registration())

    cookies = response.headers.get_list("set-cookie")
    assert all("HttpOnly" in c and "SameSite=lax" in c for c in cookies)
    refresh = next(c for c in cookies if c.startswith("waflow_refresh="))
    assert "Path=/api/v1/auth" in refresh


def test_an_email_can_register_once(client, register):
    register()

    response = client.post(f"{AUTH}/register", json=registration(business="Other"))

    assert response.status_code == 409
    assert response.json()["code"] == "email_taken"


def test_two_businesses_with_one_name_get_different_slugs(client, register, owner_engine):
    register("a@example.com", "Style Studio")
    register("b@example.com", "Style Studio")

    slugs = list(sql(owner_engine, "select slug from tenants order by created_at").scalars())

    assert slugs[0] == "style-studio"
    assert slugs[1].startswith("style-studio-")


@pytest.mark.parametrize(
    "change", [{"timezone": "Mars/Base"}, {"password": "short"}, {"industry": "mining"}, {"business_name": "   "}]
)
def test_bad_registration_input_is_refused(client, change):
    assert client.post(f"{AUTH}/register", json=registration(**change)).status_code == 422


def test_wrong_password_and_unknown_email_look_the_same(client, register):
    register()
    wrong = client.post(f"{AUTH}/login", json={"email": "asha@example.com", "password": "nope"})
    unknown = client.post(f"{AUTH}/login", json={"email": "who@example.com", "password": "nope"})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["message"] == unknown.json()["message"]


def test_five_failures_block_further_attempts(client, register):
    register()
    for _ in range(5):
        client.post(f"{AUTH}/login", json={"email": "asha@example.com", "password": "nope"})

    response = client.post(f"{AUTH}/login", json={"email": "asha@example.com", "password": PASSWORD})

    assert response.status_code == 429


def test_an_expired_access_token_is_refused_and_refresh_replaces_it(client, register, login, owner_engine):
    register()
    login()
    old = cookie(client, "waflow_refresh")
    sql(owner_engine, "update auth_sessions set access_expires_at = now() - interval '1 second'")
    assert client.get(f"{AUTH}/me").status_code == 401

    assert client.post(f"{AUTH}/refresh").status_code == 204

    assert cookie(client, "waflow_refresh") != old
    assert client.get(f"{AUTH}/me").status_code == 200


def test_an_expired_refresh_token_is_refused(client, register, login, owner_engine):
    register()
    login()
    sql(owner_engine, "update auth_sessions set refresh_expires_at = now() - interval '1 second'")

    assert client.post(f"{AUTH}/refresh").status_code == 401


def test_two_refreshes_at_once_do_not_sign_the_person_out(client, register, login):
    register()
    login()
    old = cookie(client, "waflow_refresh")
    client.post(f"{AUTH}/refresh")
    new = cookie(client, "waflow_refresh")

    use_only_refresh(client, old)
    raced = client.post(f"{AUTH}/refresh")

    assert raced.status_code == 401
    assert raced.json()["code"] == "refresh_raced"
    assert not raced.headers.get_list("set-cookie")
    use_only_refresh(client, new)
    assert client.post(f"{AUTH}/refresh").status_code == 204


@pytest.mark.parametrize("rotations", [1, 2])
def test_reusing_an_old_refresh_token_ends_the_session(client, register, login, owner_engine, rotations):
    register()
    login()
    old = cookie(client, "waflow_refresh")
    for _ in range(rotations):
        client.post(f"{AUTH}/refresh")
    new = cookie(client, "waflow_refresh")
    sql(owner_engine, "update auth_sessions set rotated_at = now() - interval '1 minute'")

    use_only_refresh(client, old)
    assert client.post(f"{AUTH}/refresh").json()["code"] == "unauthenticated"

    use_only_refresh(client, new)
    assert client.post(f"{AUTH}/refresh").status_code == 401


def test_logout_revokes_both_tokens(client, register, login):
    register()
    login()
    access, refresh = cookie(client, "waflow_access"), cookie(client, "waflow_refresh")

    assert client.post(f"{AUTH}/logout").status_code == 204

    client.cookies.set("waflow_access", access)
    assert client.get(f"{AUTH}/me").status_code == 401
    use_only_refresh(client, refresh)
    assert client.post(f"{AUTH}/refresh").status_code == 401


def reset_token(outbox):
    return re.search(r"token=([\w-]+)", outbox[-1][2]).group(1)  # type: ignore[union-attr]


def test_reset_password_works_once_and_ends_every_session(client, register, login, outbox):
    register()
    login()
    refresh = cookie(client, "waflow_refresh")
    assert client.post(f"{AUTH}/forgot-password", json={"email": "asha@example.com"}).status_code == 202
    token = reset_token(outbox)

    done = client.post(f"{AUTH}/reset-password", json={"token": token, "password": "a brand new passphrase"})

    assert done.status_code == 204
    again = client.post(f"{AUTH}/reset-password", json={"token": token, "password": "another passphrase"})
    assert again.status_code == 400
    use_only_refresh(client, refresh)
    assert client.post(f"{AUTH}/refresh").status_code == 401
    login(password="a brand new passphrase")


def test_forgot_password_says_the_same_for_unknown_addresses_and_is_limited(client, register, outbox):
    register()
    unknown = client.post(f"{AUTH}/forgot-password", json={"email": "who@example.com"})
    answers = [client.post(f"{AUTH}/forgot-password", json={"email": "asha@example.com"}) for _ in range(5)]

    assert unknown.status_code == 202
    assert {r.text for r in [unknown, *answers]} == {unknown.text}
    assert len(outbox) == 3


def test_another_sites_request_is_refused(client):
    response = client.post(f"{AUTH}/register", json=registration(), headers={"Origin": "https://evil.example"})

    assert response.status_code == 403
    assert response.json()["code"] == "origin_not_allowed"


def test_sign_in_events_are_audited(client, register, login, outbox, owner_engine):
    register()
    client.post(f"{AUTH}/login", json={"email": "asha@example.com", "password": "nope"})
    login()
    client.post(f"{AUTH}/logout")
    client.post(f"{AUTH}/forgot-password", json={"email": "asha@example.com"})
    client.post(f"{AUTH}/reset-password", json={"token": reset_token(outbox), "password": "a brand new passphrase"})

    assert actions(owner_engine) >= {
        "tenant.created",
        "auth.login",
        "auth.login_failed",
        "auth.logout",
        "auth.password_reset_requested",
        "auth.password_reset",
    }


@pytest.mark.parametrize("name", ["Asia/Calcutta", "Asia/Kolkata", "US/Eastern"])
def test_the_timezone_names_browsers_send_are_accepted(client, name):
    assert client.post(f"{AUTH}/register", json=registration(timezone=name)).status_code == 201


def test_older_reset_links_stop_working_after_a_reset(client, register, outbox):
    register()
    client.post(f"{AUTH}/forgot-password", json={"email": "asha@example.com"})
    older = reset_token(outbox)
    client.post(f"{AUTH}/forgot-password", json={"email": "asha@example.com"})
    newer = reset_token(outbox)
    client.post(f"{AUTH}/reset-password", json={"token": newer, "password": "a brand new passphrase"})

    response = client.post(f"{AUTH}/reset-password", json={"token": older, "password": "someone elses choice"})

    assert response.status_code == 400
