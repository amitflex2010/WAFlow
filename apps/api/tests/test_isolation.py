"""One business must never see or change another's records through the API."""

import pytest

TENANT = "/api/v1/tenant"


@pytest.fixture
def rival(client, register, login):
    """Business B with a setting, a member and a pending invitation; then A signs in."""
    register("b@example.com", "B Salon")
    login("b@example.com")
    client.put(f"{TENANT}/settings", json={"settings": {"secret": "b-only"}})
    invitation = client.post(f"{TENANT}/invitations", json={"email": "c@example.com", "role": "agent"}).json()
    member = client.get(f"{TENANT}/members").json()[0]
    b_tenant = client.get(TENANT).json()["id"]
    register("a@example.com", "A Salon")
    login("a@example.com")
    return {"tenant": b_tenant, "member": member["id"], "invitation": invitation["id"]}


def test_lists_show_only_the_callers_records(client, rival):
    assert client.get(TENANT).json()["name"] == "A Salon"
    assert client.get(f"{TENANT}/settings").json() == {"settings": {}}
    assert [m["email"] for m in client.get(f"{TENANT}/members").json()] == ["a@example.com"]
    assert client.get(f"{TENANT}/invitations").json() == []
    assert {e["action"] for e in client.get(f"{TENANT}/audit-logs").json()} == {"tenant.created", "auth.login"}


@pytest.mark.parametrize(
    "method, path",
    [("patch", "members/{member}"), ("delete", "members/{member}"), ("delete", "invitations/{invitation}")],
)
def test_the_others_ids_are_not_found(client, rival, method, path):
    response = client.request(method, f"{TENANT}/{path.format(**rival)}", json={"role": "viewer"})

    assert response.status_code == 404


def test_the_others_workspace_cannot_be_selected(client, rival):
    response = client.put("/api/v1/auth/active-tenant", json={"tenant_id": rival["tenant"]})

    assert response.status_code == 404
