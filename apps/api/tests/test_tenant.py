import pytest
from sqlalchemy import text

TENANT = "/api/v1/tenant"


def test_the_owner_reads_and_updates_the_business(client, register, login):
    register()
    login()

    response = client.patch(TENANT, json={"name": "Asha Studio", "timezone": "Asia/Dubai"})

    assert response.status_code == 200
    body = client.get(TENANT).json()
    assert (body["name"], body["timezone"], body["slug"], body["status"]) == (
        "Asha Studio",
        "Asia/Dubai",
        "asha-salon",
        "active",
    )


@pytest.mark.parametrize("body", [{"timezone": "Nowhere/City"}, {"name": " "}, {"status": "active"}, {"slug": "x"}])
def test_fields_that_cannot_be_set_are_refused(client, register, login, body):
    register()
    login()

    assert client.patch(TENANT, json=body).status_code == 422


def test_settings_are_stored_and_replaced_by_key(client, register, login):
    register()
    login()

    client.put(f"{TENANT}/settings", json={"settings": {"greeting": "hi", "hours.weekend": {"open": False}}})
    client.put(f"{TENANT}/settings", json={"settings": {"greeting": "hello"}})

    assert client.get(f"{TENANT}/settings").json() == {
        "settings": {"greeting": "hello", "hours.weekend": {"open": False}}
    }


@pytest.mark.parametrize("settings", [{"Bad Key": 1}, {"big": "x" * 9000}])
def test_bad_settings_are_refused(client, register, login, settings):
    register()
    login()

    assert client.put(f"{TENANT}/settings", json={"settings": settings}).status_code == 422


def set_status(owner_engine, status):
    with owner_engine.begin() as connection:
        connection.execute(text("update tenants set status = :s"), {"s": status})


def test_a_suspended_business_can_be_read_but_not_changed(client, register, login, owner_engine):
    register()
    login()
    set_status(owner_engine, "suspended")

    assert client.get(TENANT).status_code == 200
    response = client.patch(TENANT, json={"name": "New"})
    assert response.status_code == 403
    assert response.json()["code"] == "tenant_suspended"


@pytest.mark.parametrize("status", ["cancelled", "deleted"])
def test_a_closed_business_cannot_be_opened(client, register, login, owner_engine, status):
    register()
    login()
    set_status(owner_engine, status)

    assert client.get(TENANT).status_code == 403


def test_changes_are_audited_and_readable_by_the_owner(client, register, login):
    register()
    login()
    client.patch(TENANT, json={"name": "Asha Studio"})
    client.put(f"{TENANT}/settings", json={"settings": {"greeting": "hi"}})

    entries = client.get(f"{TENANT}/audit-logs").json()

    assert {"tenant.created", "tenant.updated", "tenant.settings_updated"} <= {e["action"] for e in entries}
    assert all(e["correlation_id"] for e in entries)
