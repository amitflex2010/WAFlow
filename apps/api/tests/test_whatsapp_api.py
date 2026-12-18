import json

import pytest
from conftest import PASSWORD
from sqlalchemy import text

from app.core.context import tenant_session
from app.services import whatsapp

BASE = "/api/v1/whatsapp"
TO = "+919800000001"


def tenant_id(client):
    return client.get("/api/v1/auth/me").json()["active_tenant_id"]


@pytest.fixture
def account(client, register, login, meta):
    register()
    login()
    with tenant_session(tenant_id(client), "system") as context:
        return str(whatsapp.connect(context, "900", "555", "EAAG-secret").id)


def send(client, account, **changes):
    body = {"account_id": account, "to": TO, "type": "text", "text": "Hello"} | changes
    return client.post(f"{BASE}/messages", json=body)


def audit_rows(owner_engine, client):
    with tenant_session(tenant_id(client), "system") as context:
        return str(context.db.execute(text("select action, metadata from audit_logs")).all())


def test_accounts_are_listed_without_any_token(client, account):
    response = client.get(f"{BASE}/accounts")

    assert response.status_code == 200
    assert response.json()[0]["display_phone_number"] == "+1 555 0100"
    assert response.json()[0]["connection_status"] == "connected"
    assert "EAAG" not in response.text and "secret" not in response.text


def test_a_text_and_a_template_are_sent(client, account, meta, owner_engine):
    first = send(client, account)
    second = send(
        client,
        account,
        type="template",
        text=None,
        template={"name": "hello", "language": "en_US", "parameters": ["A"]},
    )

    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json()["provider_message_id"].startswith("wamid.")
    assert json.loads(meta.requests[-1].content)["template"]["name"] == "hello"
    log = audit_rows(owner_engine, client)
    assert first.json()["provider_message_id"] in log
    assert TO not in log and "Hello" not in log


@pytest.mark.parametrize(
    "change",
    [{"to": "9800000001"}, {"text": None}, {"text": "x" * 4097}, {"type": "template"}, {"type": "image"}],
)
def test_bad_messages_are_refused_before_meta_is_called(client, account, meta, change):
    calls = len(meta.requests)

    assert send(client, account, **change).status_code == 422
    assert len(meta.requests) == calls


@pytest.mark.parametrize(
    "failure, status, code",
    [
        ((400, 131047), 409, "outside_service_window"),
        ((429, 130429), 429, "whatsapp_rate_limited"),
        ((500, 1), 502, "whatsapp_unavailable"),
        ((400, 100), 422, "whatsapp_rejected"),
        ((401, 190), 409, "whatsapp_token_invalid"),
    ],
)
def test_provider_failures_are_explained(client, account, meta, failure, status, code):
    meta.error = failure

    response = send(client, account)

    assert (response.status_code, response.json()["code"]) == (status, code)
    assert "EAAG" not in response.text


def test_an_expired_token_is_remembered(client, account, meta):
    meta.error = (401, 190)

    response = client.get(f"{BASE}/accounts/{account}/status")

    assert response.status_code == 200
    assert response.json()["connection_status"] == "token_invalid"
    meta.error = None
    assert client.get(f"{BASE}/accounts/{account}/status").json()["connection_status"] == "connected"


def test_disconnecting_deletes_the_token_and_stops_sending(client, account):
    assert client.delete(f"{BASE}/accounts/{account}").status_code == 204

    assert send(client, account).json()["code"] == "whatsapp_disconnected"
    with tenant_session(tenant_id(client), "system") as context:
        assert context.db.execute(text("select count(*) from secrets")).scalar() == 0


def test_another_business_cannot_use_the_account(client, account, register, login, meta):
    register("rival@example.com", "Rival")
    login("rival@example.com")
    calls = len(meta.requests)

    assert send(client, account).status_code == 404
    assert client.get(f"{BASE}/accounts/{account}/status").status_code == 404
    assert client.delete(f"{BASE}/accounts/{account}").status_code == 404
    assert client.get(f"{BASE}/accounts").json() == []
    assert len(meta.requests) == calls


@pytest.mark.parametrize(
    "role, read, send_, manage", [("manager", 200, 201, 403), ("agent", 403, 201, 403), ("viewer", 403, 403, 403)]
)
def test_roles(client, account, outbox, role, read, send_, manage):
    client.post("/api/v1/tenant/invitations", json={"email": "p@example.com", "role": role})
    token = outbox[-1][2].split("token=")[1].split()[0]
    client.cookies.clear()
    client.post("/api/v1/auth/accept-invitation", json={"token": token, "full_name": "P", "password": PASSWORD})

    assert client.get(f"{BASE}/accounts").status_code == read
    assert send(client, account).status_code == send_
    assert client.delete(f"{BASE}/accounts/{account}").status_code == manage
