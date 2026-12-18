import pytest
from conftest import PASSWORD
from inbound_helpers import post_webhook, text_message

from app import cli
from app.core.context import tenant_session
from app.integrations.meta_whatsapp.client import MetaError
from app.services import whatsapp

BASE = "/api/v1/conversations"


@pytest.fixture
def conversation(client, register, login, meta, jobs):
    register()
    login()
    tenant_id = client.get("/api/v1/auth/me").json()["active_tenant_id"]
    with tenant_session(tenant_id, "system") as context:
        whatsapp.connect(context, "900", "111", "t")
    post_webhook(client, "111", messages=[text_message("m2", "second", at=200), text_message("m1", "first", at=100)])
    jobs.run()
    return client.get(BASE).json()[0]


def test_history_is_in_the_order_the_customer_wrote_it(client, conversation):
    assert conversation["contact"]["phone_e164"] == "+919800000001"
    assert conversation["status"] == "open"

    messages = client.get(f"{BASE}/{conversation['id']}/messages").json()

    assert [m["text_body"] for m in messages] == ["first", "second"]
    page = client.get(f"{BASE}/{conversation['id']}/messages", params={"limit": 1, "offset": 1}).json()
    assert [m["text_body"] for m in page] == ["second"]
    assert client.get(f"{BASE}/{conversation['id']}/messages", params={"limit": 101}).status_code == 422


def test_another_business_sees_nothing(client, conversation, register, login):
    register("rival@example.com", "Rival")
    login("rival@example.com")

    assert client.get(BASE).json() == []
    assert client.get(f"{BASE}/{conversation['id']}/messages").status_code == 404


def test_a_viewer_cannot_read_conversations(client, conversation, outbox):
    client.post("/api/v1/tenant/invitations", json={"email": "v@example.com", "role": "viewer"})
    token = outbox[-1][2].split("token=")[1].split()[0]
    client.cookies.clear()
    client.post("/api/v1/auth/accept-invitation", json={"token": token, "full_name": "V", "password": PASSWORD})

    assert client.get(BASE).status_code == 403


def test_connecting_subscribes_the_app_to_the_business_account(two_tenants, meta):
    with tenant_session(two_tenants["a"][0], "system") as context:
        whatsapp.connect(context, "900", "111", "t")

    assert ("POST", "/v27.0/900/subscribed_apps") in [(r.method, r.url.path) for r in meta.requests]


def test_a_failed_subscription_stores_nothing(two_tenants, meta, monkeypatch):
    def refuse(*args):
        raise MetaError("rejected", 100)

    monkeypatch.setattr("app.integrations.meta_whatsapp.client.MetaClient.subscribe_app", refuse)
    with tenant_session(two_tenants["a"][0], "system") as context:
        with pytest.raises(MetaError):
            whatsapp.connect(context, "900", "111", "t")
        assert whatsapp.accounts(context) == []


def test_the_command_accepts_the_slug_in_any_case(client, register, meta, monkeypatch):
    register()
    monkeypatch.setenv("META_ACCESS_TOKEN", "t")

    cli.main(["connect-whatsapp", "Asha-Salon", "--waba-id", "900", "--phone-number-id", "555"])

    assert meta.requests
