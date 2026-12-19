import time

import pytest
from agent_helpers import make_agent
from inbound_helpers import post_webhook, text_message
from sqlalchemy import text

from app.core.config import settings
from app.core.context import tenant_session
from app.services import whatsapp

URL = "/api/v1/llm-key"
OWN = "sk-tenant-own-key-9876"
SHARED = "test-openai-key"


@pytest.fixture
def owner(client, register, login):
    tenant = register()["tenant_id"]
    login()
    return tenant


def rows(tenant_id, sql):
    with tenant_session(tenant_id, "system") as context:
        return [tuple(r) for r in context.db.execute(text(sql)).all()]


def save(client, key=OWN):
    return client.put(URL, json={"key": key})


def try_agent(client, tenant_id):
    agent_id = make_agent(tenant_id)
    return client.post(f"/api/v1/agents/{agent_id}/test", json={"message": "hi"})


def test_without_a_key_of_its_own_a_tenant_uses_the_shared_one(client, owner, llm):
    assert client.get(URL).json() == {"own_key": False, "last4": None, "last_error": None}

    assert try_agent(client, owner).status_code == 200

    assert llm.keys == [SHARED]
    assert rows(owner, "select kind, key_source from llm_usage") == [("chat", "shared")]


def test_a_saved_key_is_checked_stored_encrypted_and_used(client, owner, llm):
    response = save(client)

    assert response.json() == {"own_key": True, "last4": "9876", "last_error": None}
    assert llm.keys == [OWN]  # the check
    assert OWN not in response.text + client.get(URL).text
    assert OWN not in str(rows(owner, "select ciphertext from secrets"))
    assert try_agent(client, owner).status_code == 200
    assert llm.keys == [OWN, OWN]
    assert rows(owner, "select key_source from llm_usage") == [("tenant",)]


def test_replacing_and_removing_a_key_leaves_no_old_secret(client, owner, llm):
    save(client)
    save(client, "sk-second-key-1111")
    assert rows(owner, "select count(*) from secrets") == [(1,)]

    assert client.delete(URL).status_code == 204

    assert rows(owner, "select count(*) from secrets") == [(0,)]
    try_agent(client, owner)
    assert llm.keys[-1] == SHARED


@pytest.mark.parametrize(
    "failure, status, code",
    [
        ((401, "invalid_api_key"), 422, "key_rejected"),
        ((429, "insufficient_quota"), 422, "key_no_credit"),
        ((500, "server_error"), 502, "provider_unavailable"),
    ],
)
def test_a_key_that_does_not_work_is_not_saved(client, owner, llm, failure, status, code):
    llm.key_errors[OWN] = failure

    response = save(client)

    assert (response.status_code, response.json()["code"]) == (status, code)
    assert OWN not in response.text
    assert client.get(URL).json()["own_key"] is False


def test_a_key_that_stops_working_is_never_swapped_for_the_shared_one(client, owner, llm):
    save(client)
    llm.key_errors[OWN] = (401, "invalid_api_key")

    response = try_agent(client, owner)

    assert (response.status_code, response.json()["code"]) == (502, "llm_unauthorized")
    assert SHARED not in llm.keys
    assert client.get(URL).json()["last_error"] == "unauthorized"
    llm.key_errors.clear()
    client.post(f"/api/v1/agents/{client.get('/api/v1/agents').json()[0]['id']}/test", json={"message": "hi"})
    assert client.get(URL).json()["last_error"] is None


def test_customers_are_answered_on_the_tenants_key(client, owner, llm, meta, jobs):
    with tenant_session(owner, "system") as context:
        whatsapp.connect(context, "900", "111", "t")
    make_agent(owner, fallback_message="Later.")
    save(client)

    def customer(message_id):
        post_webhook(client, "111", messages=[text_message(message_id, "hi", at=int(time.time()))])
        for _ in range(4):
            if jobs.queued:
                jobs.run()

    customer("m1")
    assert set(llm.keys) == {OWN}
    llm.key_errors[OWN] = (429, "insufficient_quota")
    customer("m2")

    assert SHARED not in llm.keys
    assert ("Later.",) in rows(owner, "select text_body from messages where direction = 'outbound'")
    assert client.get(URL).json()["last_error"] == "quota"


def test_a_tenant_with_its_own_key_needs_no_shared_one(client, owner, monkeypatch):
    save(client)
    monkeypatch.setattr(settings, "openai_api_key", "")
    agent_id = make_agent(owner, status="draft")

    assert client.post(f"/api/v1/agents/{agent_id}/activate", json={}).status_code == 200


def test_one_tenants_key_is_not_anothers(client, owner, register, login, llm):
    save(client)
    other = register("rival@example.com", "Rival")["tenant_id"]
    login("rival@example.com")

    assert client.get(URL).json()["own_key"] is False
    try_agent(client, other)
    assert llm.keys[-1] == SHARED


def test_only_those_who_manage_the_assistant_may_see_or_set_the_key(client, owner, outbox):
    client.post("/api/v1/tenant/invitations", json={"email": "m@example.com", "role": "manager"})
    token = outbox[-1][2].split("token=")[1].split()[0]
    client.cookies.clear()
    client.post(
        "/api/v1/auth/accept-invitation",
        json={"token": token, "full_name": "M", "password": "correct horse battery"},
    )

    assert client.get(URL).status_code == 403
    assert save(client).status_code == 403
    assert client.delete(URL).status_code == 403
