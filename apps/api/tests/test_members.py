import re
import uuid

import pytest
from conftest import PASSWORD
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

TENANT = "/api/v1/tenant"


def link_token(outbox):
    return re.search(r"token=([\w-]+)", outbox[-1][2]).group(1)  # type: ignore[union-attr]


def invite(client, outbox, email, role):
    response = client.post(f"{TENANT}/invitations", json={"email": email, "role": role})
    assert response.status_code == 201, response.text
    return link_token(outbox)


def join(client, token, **body):
    client.cookies.clear()
    body = {"token": token, "full_name": "New Person", "password": PASSWORD} | body
    return client.post("/api/v1/auth/accept-invitation", json=body)


@pytest.fixture
def team(client, register, login, outbox):
    """A business with one person in each role, keyed by role."""
    register("owner@example.com")
    login("owner@example.com")
    links = {
        role: invite(client, outbox, f"{role}@example.com", role) for role in ("admin", "manager", "agent", "viewer")
    }
    for token in links.values():
        assert join(client, token).status_code == 204
    login("owner@example.com")
    return {m["email"].split("@")[0]: m for m in client.get(f"{TENANT}/members").json()}


EVERYONE = ["owner", "admin", "manager", "agent", "viewer"]
ADMINS = ["owner", "admin"]


@pytest.mark.parametrize(
    "method, path, body, allowed",
    [
        ("get", "", None, EVERYONE),
        ("patch", "", {"name": "x"}, ADMINS),
        ("get", "/settings", None, EVERYONE),
        ("put", "/settings", {"settings": {"a": 1}}, ADMINS),
        ("get", "/members", None, ["owner", "admin", "manager"]),
        ("get", "/invitations", None, ADMINS),
        ("post", "/invitations", {"email": "z@example.com", "role": "agent"}, ADMINS),
        ("get", "/audit-logs", None, ADMINS),
    ],
)
def test_each_role_may_do_only_its_own_things(client, team, login, method, path, body, allowed):
    for role in EVERYONE:
        login(f"{role}@example.com")
        response = client.request(method, f"{TENANT}{path}", json=body)

        assert (response.status_code < 300) == (role in allowed), f"{role} {method} {path}: {response.status_code}"


def test_invited_people_join_with_their_role(team):
    assert {name: m["role"] for name, m in team.items()} == {r: r for r in EVERYONE}


def test_an_owner_changes_a_role_and_removes_a_member(client, team):
    agent = team["agent"]["id"]

    assert client.patch(f"{TENANT}/members/{agent}", json={"role": "manager"}).status_code == 200
    assert client.delete(f"{TENANT}/members/{agent}").status_code == 204

    assert "agent@example.com" not in {m["email"] for m in client.get(f"{TENANT}/members").json()}


def test_a_removed_member_loses_access_at_once(client, team, login):
    login("agent@example.com")
    agents_cookies = dict(client.cookies)
    login("owner@example.com")
    client.delete(f"{TENANT}/members/{team['agent']['id']}")

    client.cookies.clear()
    client.cookies.update(agents_cookies)

    assert client.get(TENANT).status_code == 403


def test_the_last_owner_cannot_be_demoted_or_removed(client, team):
    owner = team["owner"]["id"]

    demoted = client.patch(f"{TENANT}/members/{owner}", json={"role": "admin"})
    removed = client.delete(f"{TENANT}/members/{owner}")

    assert (demoted.status_code, removed.status_code) == (409, 409)


def test_only_an_owner_hands_out_or_takes_away_ownership(client, team, login, outbox):
    login("admin@example.com")
    member = f"{TENANT}/members"

    assert client.patch(f"{member}/{team['agent']['id']}", json={"role": "owner"}).status_code == 403
    assert client.patch(f"{member}/{team['owner']['id']}", json={"role": "agent"}).status_code == 403
    assert client.delete(f"{member}/{team['owner']['id']}").status_code == 403
    assert client.post(f"{TENANT}/invitations", json={"email": "z@example.com", "role": "owner"}).status_code == 403


def test_an_invitation_works_once_and_expires(client, register, login, outbox, owner_engine):
    register("owner@example.com")
    login("owner@example.com")
    first = invite(client, outbox, "a@example.com", "agent")
    second = invite(client, outbox, "b@example.com", "agent")

    assert join(client, first).status_code == 204
    assert join(client, first).status_code == 400
    with owner_engine.begin() as connection:
        connection.execute(text("update email_tokens set expires_at = now() - interval '1 second'"))
    assert join(client, second).status_code == 400


def leave(client, login, email):
    """An account that belongs to no business: it joined the signed-in owner's and was removed."""
    member = next(m for m in client.get(f"{TENANT}/members").json() if m["email"] == email)
    assert client.delete(f"{TENANT}/members/{member['id']}").status_code == 204


def test_an_email_that_belongs_to_a_business_cannot_join_another(client, register, login, outbox):
    register("owner@example.com", "Asha Salon")
    register("ravi@example.com", "Ravi Salon")
    login("owner@example.com")
    token = invite(client, outbox, "ravi@example.com", "manager")

    login("ravi@example.com")
    refused = client.post("/api/v1/auth/accept-invitation", json={"token": token})

    assert refused.status_code == 409
    assert refused.json()["code"] == "one_business"
    me = client.get("/api/v1/auth/me").json()
    assert [(m["name"], m["role"]) for m in me["memberships"]] == [("Ravi Salon", "owner")]
    # The refusal does not use the link up, and the inviter is told nothing about the other business.
    login("owner@example.com")
    assert [i["email"] for i in client.get(f"{TENANT}/invitations").json()] == ["ravi@example.com"]


def test_an_account_without_a_business_must_be_signed_in_to_join_one(client, register, login, outbox):
    register("owner@example.com", "Asha Salon")
    login("owner@example.com")
    assert join(client, invite(client, outbox, "ravi@example.com", "agent")).status_code == 204
    login("owner@example.com")
    leave(client, login, "ravi@example.com")
    token = invite(client, outbox, "ravi@example.com", "manager")

    anonymous = join(client, token, password="someone elses guess")
    assert anonymous.status_code == 401
    assert anonymous.json()["code"] == "sign_in_required"

    login("ravi@example.com")
    assert client.post("/api/v1/auth/accept-invitation", json={"token": token}).status_code == 204
    me = client.get("/api/v1/auth/me").json()
    assert [(m["name"], m["role"]) for m in me["memberships"]] == [("Asha Salon", "manager")]


def test_the_database_itself_refuses_a_second_business_for_one_login(client, register, owner_engine):
    register("owner@example.com", "Asha Salon")
    register("ravi@example.com", "Ravi Salon")

    with pytest.raises(IntegrityError), owner_engine.begin() as connection:
        asha = connection.execute(text("select id from tenants where name = 'Asha Salon'")).scalar_one()
        ravi = connection.execute(text("select id from users where email = 'ravi@example.com'")).scalar_one()
        connection.execute(text("select set_config('app.tenant_id', :t, true)"), {"t": str(asha)})
        connection.execute(
            text("insert into tenant_users (tenant_id, user_id, role) values (:t, :u, 'agent')"),
            {"t": asha, "u": ravi},
        )


def test_invitations_to_one_address_are_limited(client, register, login):
    register()
    login()
    body = {"email": "a@example.com", "role": "agent"}

    statuses = [client.post(f"{TENANT}/invitations", json=body).status_code for _ in range(11)]

    assert statuses == [201] * 10 + [429]


def test_unknown_member_is_not_found(client, register, login):
    register()
    login()

    assert client.delete(f"{TENANT}/members/{uuid.uuid4()}").status_code == 404


def test_a_second_invitation_dies_when_the_first_is_accepted(client, register, login, outbox):
    register("owner@example.com")
    login("owner@example.com")
    first = invite(client, outbox, "a@example.com", "agent")
    second = invite(client, outbox, "a@example.com", "admin")
    assert join(client, first).status_code == 204

    login("a@example.com")
    assert client.post("/api/v1/auth/accept-invitation", json={"token": second}).status_code == 400
    login("owner@example.com")
    assert client.get(f"{TENANT}/invitations").json() == []


def test_a_removed_member_cannot_rejoin_with_an_old_link(client, register, login, outbox):
    register("owner@example.com")
    login("owner@example.com")
    link = invite(client, outbox, "ravi@example.com", "agent")
    # Ravi joins by a newer link, then is removed while the first one is still unused.
    assert join(client, invite(client, outbox, "ravi@example.com", "agent")).status_code == 204
    login("owner@example.com")
    leave(client, login, "ravi@example.com")

    login("ravi@example.com")
    assert client.post("/api/v1/auth/accept-invitation", json={"token": link}).status_code == 400
