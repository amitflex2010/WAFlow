import json
import time
import uuid

import pytest
from agent_helpers import make_agent
from document_helpers import upload
from inbound_helpers import post_webhook, text_message
from sqlalchemy import text

from app import cli
from app.core.context import tenant_session
from app.services import operations, whatsapp

PLATFORM = "/api/v1/platform"
ROUTES = [f"{PLATFORM}/usage", f"{PLATFORM}/jobs/failed", f"{PLATFORM}/health"]


@pytest.fixture
def world(client, register, login, meta, jobs):
    """A business with a connected number, and a super admin. The owner is signed in."""
    shop = register()["tenant_id"]
    with tenant_session(shop, "system") as context:
        whatsapp.connect(context, "900", "111", "t")
    register("root@example.com", "Platform")
    cli.main(["grant-platform-admin", "root@example.com"])
    login()
    return shop


def as_admin(login):
    login("root@example.com")


def drain(jobs):
    for _ in range(8):
        if jobs.queued:
            jobs.run()


def receive(client, jobs, message_id, body="When do you open?", run=True):
    message = text_message(message_id, body, at=int(time.time()))
    post_webhook(client, "111", messages=[message])
    if run:
        drain(jobs)


def usage_of(client, tenant_id, **params):
    response = client.get(f"{PLATFORM}/usage", params=params)
    assert response.status_code == 200, response.text
    return next(t for t in response.json()["tenants"] if t["id"] == tenant_id)


def scalar(tenant_id, sql):
    with tenant_session(tenant_id, "system") as context:
        return context.db.execute(text(sql)).scalar()


@pytest.mark.parametrize("url", ROUTES)
def test_a_tenant_owner_cannot_use_platform_views(client, world, url):
    assert client.get(url).status_code == 403
    assert client.delete(f"{PLATFORM}/tenants/{world}/whatsapp").status_code == 403
    client.cookies.clear()
    assert client.get(url).status_code == 401


def test_usage_counts_each_business_and_shows_no_content(client, jobs, llm, login, world):
    make_agent(world)
    upload(client, "secret-plans.txt", b"We open at ten.")
    drain(jobs)
    receive(client, jobs, "m1", "my private question")
    llm.decision = {"intent": "complaint", "action": "handoff", "reply_text": "x", "handoff_reason": "x"}
    receive(client, jobs, "m2", "bad service")
    as_admin(login)

    found = usage_of(client, world)

    assert (found["status"], found["whatsapp_status"]) == ("active", "connected")
    assert (found["messages_in"], found["ai_replies"], found["handoffs"], found["chats_waiting"]) == (2, 2, 1, 1)
    assert found["messages_out"] == 2
    assert (found["documents_ready"], found["documents_failed"]) == (1, 0)
    assert found["tokens_shared"] > 240 and found["tokens_own"] == 0
    everything = json.dumps(client.get(f"{PLATFORM}/usage").json())
    for private in ("private question", "secret-plans", "919800000001"):
        assert private not in everything


def test_usage_looks_only_at_the_days_asked(client, jobs, login, world):
    receive(client, jobs, "m1")
    with tenant_session(world, "system") as context:
        context.db.execute(text("update messages set created_at = now() - interval '10 days'"))
        context.db.commit()
    as_admin(login)

    assert usage_of(client, world, days=7)["messages_in"] == 0
    assert usage_of(client, world, days=30)["messages_in"] == 1
    assert client.get(f"{PLATFORM}/usage", params={"days": 0}).status_code == 422


def test_what_failed_is_listed_with_its_code_only(client, jobs, meta, llm, login, world):
    make_agent(world)
    llm.error = (401, "invalid_api_key")
    meta.error = (400, 131026)
    receive(client, jobs, "m1", "my private question")
    llm.embed_error = (401, "invalid_api_key")
    upload(client, "secret-plans.txt", b"We open at ten.")
    drain(jobs)
    with tenant_session(world, "system") as context:
        context.db.execute(
            text(
                "insert into webhook_events (tenant_id, event_type, payload, processing_status, error_code)"
                " values (:t, 'message', '{}', 'failed', 'no_sender')"
            ),
            {"t": world},
        )
        context.db.commit()
    as_admin(login)

    found = client.get(f"{PLATFORM}/jobs/failed").json()

    by_kind = {f["kind"]: f for f in found}
    assert set(by_kind) == {"webhook", "message", "assistant", "document"}
    assert by_kind["message"]["code"] == "131026"
    assert by_kind["assistant"]["code"] == "llm_unauthorized" or by_kind["assistant"]["code"] == "unauthorized"
    assert by_kind["webhook"]["code"] == "no_sender"
    assert all(f["tenant_id"] == world and f["tenant_name"] == "Asha Salon" and f["at"] for f in found)
    assert "private question" not in str(found) and "secret-plans" not in str(found)
    assert len(client.get(f"{PLATFORM}/jobs/failed", params={"limit": 2}).json()) == 2
    assert usage_of(client, world)["failures"] == 4


def test_health_reports_each_part_and_survives_one_being_down(client, login, world, monkeypatch):
    monkeypatch.setattr(operations, "count_workers", lambda: 1)
    monkeypatch.setattr(operations, "queue_lengths", lambda: {"ai": 3})
    as_admin(login)

    found = client.get(f"{PLATFORM}/health").json()

    assert (found["database"], found["queue_broker"], found["workers"], found["queues"]) == (True, True, 1, {"ai": 3})
    assert found["events"] == {} and found["outbound"] == {} and found["runs"] == {}

    def broken():
        raise ConnectionError("down")

    monkeypatch.setattr(operations, "queue_lengths", broken)
    monkeypatch.setattr(operations, "count_workers", broken)
    found = client.get(f"{PLATFORM}/health").json()
    assert (found["database"], found["queue_broker"], found["workers"], found["queues"]) == (True, False, 0, {})


def test_nothing_is_sent_for_a_suspended_business_even_if_queued_before(client, jobs, meta, login, world):
    receive(client, jobs, "m1")
    conversation = client.get("/api/v1/conversations").json()[0]["id"]
    assert client.post(f"/api/v1/conversations/{conversation}/reply", json={"text": "hello"}).status_code == 200
    as_admin(login)
    body = {"status": "suspended", "reason": "unpaid"}
    assert client.patch(f"{PLATFORM}/tenants/{world}/status", json=body).status_code == 200
    calls = len(meta.requests)

    drain(jobs)

    assert len(meta.requests) == calls
    assert scalar(world, "select error_code from messages where direction = 'outbound'") == "tenant_suspended"
    login()
    refused = client.post(f"/api/v1/conversations/{conversation}/reply", json={"text": "again"})
    assert refused.json()["code"] == "tenant_suspended"


def test_the_super_admin_disconnects_a_number(client, login, world):
    as_admin(login)

    assert client.delete(f"{PLATFORM}/tenants/{world}/whatsapp").status_code == 204

    assert client.get(f"{PLATFORM}/tenants/{world}").json()["whatsapp"] is None
    assert scalar(world, "select count(*) from audit_logs where action = 'whatsapp.disconnected'") == 1
    assert client.delete(f"{PLATFORM}/tenants/{uuid.uuid4()}/whatsapp").status_code == 404


def test_health_and_queue_counts_include_assistant_runs(client, jobs, login, world, monkeypatch):
    monkeypatch.setattr(operations, "count_workers", lambda: 1)
    make_agent(world)
    receive(client, jobs, "m1")
    as_admin(login)

    assert client.get(f"{PLATFORM}/health").json()["runs"] == {"succeeded": 1}
    assert client.get(f"{PLATFORM}/queue").json()["runs"] == {"succeeded": 1}
