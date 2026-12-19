import time

import pytest
from conftest import PASSWORD
from inbound_helpers import post_webhook, text_message
from sqlalchemy import text

from app.core.config import settings
from app.core.context import tenant_session
from app.services import whatsapp

BASE = "/api/v1/agents"
NEW = {"name": "Help desk", "system_prompt": "Be kind.", "policy": {"business_facts": "Open 10 to 8."}}


@pytest.fixture
def owner(client, register, login):
    register()
    login()
    return client.get("/api/v1/auth/me").json()["active_tenant_id"]


def create(client, **changes):
    response = client.post(BASE, json=NEW | changes)
    assert response.status_code == 201, response.text
    return response.json()


def test_an_agent_starts_as_a_draft_with_version_one(client, owner):
    agent = create(client)

    assert (agent["status"], agent["active_version"], agent["latest"]["version"]) == ("draft", None, 1)
    assert agent["latest"]["policy"]["business_facts"] == "Open 10 to 8."
    assert [a["id"] for a in client.get(BASE).json()] == [agent["id"]]


def test_editing_makes_a_new_version_and_only_activation_puts_it_live(client, owner):
    agent = create(client)
    url = f"{BASE}/{agent['id']}"
    assert client.post(f"{url}/activate", json={}).json()["active_version"] == 1

    edited = client.patch(url, json={"policy": {"business_facts": "Open 9 to 5."}}).json()

    assert (edited["active_version"], edited["latest"]["version"]) == (1, 2)
    assert edited["latest"]["system_prompt"] == "Be kind."
    assert client.post(f"{url}/activate", json={}).json()["active_version"] == 2
    assert client.post(f"{url}/activate", json={"version": 1}).json()["active_version"] == 1
    assert [v["version"] for v in client.get(f"{url}/versions").json()] == [2, 1]
    assert client.patch(url, json={"name": "Desk"}).json()["latest"]["version"] == 2
    assert client.post(f"{url}/activate", json={"version": 7}).status_code == 404


def test_activating_one_agent_retires_the_other(client, owner):
    first, second = create(client), create(client, name="Second")
    client.post(f"{BASE}/{first['id']}/activate", json={})

    client.post(f"{BASE}/{second['id']}/activate", json={})

    assert {a["name"]: a["status"] for a in client.get(BASE).json()} == {"Help desk": "inactive", "Second": "active"}


@pytest.mark.parametrize(
    "changes",
    [{"policy": {"surprise": True}}, {"system_prompt": ""}, {"temperature": 3}, {"default_model": "a b"}],
)
def test_bad_configuration_is_refused(client, owner, changes):
    assert client.post(BASE, json=NEW | changes).status_code == 422


def test_an_agent_cannot_be_activated_without_a_model(client, owner, monkeypatch):
    agent = create(client)
    monkeypatch.setattr(settings, "openai_api_key", "")

    response = client.post(f"{BASE}/{agent['id']}/activate", json={})

    assert (response.status_code, response.json()["code"]) == (409, "llm_not_configured")


def test_trying_an_agent_sends_nothing_and_is_metered(client, owner, llm, meta, jobs):
    agent = create(client)

    response = client.post(f"{BASE}/{agent['id']}/test", json={"message": "When do you open?"})

    assert response.json() == {
        "action": "reply",
        "reply_text": "We open at 10.",
        "intent": "faq",
        "handoff_reason": None,
        "version": 1,
        "sources": [],
        "input_tokens": 100,
        "output_tokens": 20,
    }
    assert meta.requests == [] and jobs.queued == []
    with tenant_session(owner, "system") as context:
        assert context.db.execute(text("select count(*) from llm_usage where run_id is null")).scalar() == 1
        assert context.db.execute(text("select count(*) from messages")).scalar() == 0


def test_a_failed_try_is_explained_and_metered(client, owner, llm):
    agent = create(client)
    llm.error = (401, "invalid_api_key")

    response = client.post(f"{BASE}/{agent['id']}/test", json={"message": "hi"})

    assert (response.status_code, response.json()["code"]) == (502, "llm_unauthorized")
    assert "secret" not in response.text
    with tenant_session(owner, "system") as context:
        assert context.db.execute(text("select error_code from llm_usage")).scalar() == "unauthorized"


def test_trying_is_limited(client, owner, llm):
    agent = create(client)
    url = f"{BASE}/{agent['id']}/test"
    codes = [client.post(url, json={"message": "hi"}).status_code for _ in range(31)]

    assert codes == [200] * 30 + [429]


def test_another_business_cannot_see_or_use_an_agent(client, owner, register, login, llm):
    agent = create(client)
    register("rival@example.com", "Rival")
    login("rival@example.com")
    url = f"{BASE}/{agent['id']}"

    assert client.get(BASE).json() == []
    assert client.get(url).status_code == 404
    assert client.patch(url, json={"name": "x"}).status_code == 404
    assert client.post(f"{url}/activate", json={}).status_code == 404
    assert client.post(f"{url}/test", json={"message": "hi"}).status_code == 404
    assert llm.requests == []


@pytest.mark.parametrize("role, read, manage", [("manager", 200, 403), ("agent", 403, 403), ("viewer", 403, 403)])
def test_roles(client, owner, outbox, role, read, manage):
    client.post("/api/v1/tenant/invitations", json={"email": "p@example.com", "role": role})
    token = outbox[-1][2].split("token=")[1].split()[0]
    client.cookies.clear()
    client.post("/api/v1/auth/accept-invitation", json={"token": token, "full_name": "P", "password": PASSWORD})

    assert client.get(BASE).status_code == read
    assert client.post(BASE, json=NEW).status_code == manage


def test_a_conversation_can_be_taken_over_and_handed_back(client, owner, meta, jobs, llm):
    with tenant_session(owner, "system") as context:
        whatsapp.connect(context, "900", "111", "t")
    agent = create(client)
    client.post(f"{BASE}/{agent['id']}/activate", json={})

    def customer(message_id):
        post_webhook(client, "111", messages=[text_message(message_id, "Hi", at=int(time.time()))])
        for _ in range(4):
            if jobs.queued:
                jobs.run()

    customer("m1")
    conversation = client.get("/api/v1/conversations").json()[0]["id"]
    base = f"/api/v1/conversations/{conversation}"

    assert client.post(f"{base}/handoff").json()["status"] == "human_required"
    customer("m2")
    assert len(llm.requests) == 1
    assert client.post(f"{base}/resume-ai").json()["status"] == "open"
    customer("m3")
    assert len(llm.requests) == 2
    assert client.post("/api/v1/conversations/00000000-0000-0000-0000-000000000000/handoff").status_code == 404
