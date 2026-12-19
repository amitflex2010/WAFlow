import time

import pytest
from agent_helpers import make_agent
from conftest import PASSWORD
from inbound_helpers import post_webhook, profile, text_message
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.core.context import tenant_session
from app.services import whatsapp
from app.services.agent import runtime

BASE = "/api/v1/conversations"
OWNER = "asha@example.com"


@pytest.fixture
def shop(client, register, login, meta, jobs):
    """A business with a connected number, its owner signed in."""
    tenant_id = register()["tenant_id"]
    login()
    with tenant_session(tenant_id, "system") as context:
        whatsapp.connect(context, "900", "111", "t")
    return tenant_id


def drain(jobs):
    for _ in range(8):
        if jobs.queued:
            jobs.run()


def receive(client, jobs, message_id, body="When do you open?", run=True, **extra):
    extra.setdefault("at", int(time.time()))
    post_webhook(client, "111", contacts=[profile()], messages=[text_message(message_id, body, **extra)])
    if run:
        drain(jobs)


def only(client):
    [conversation] = client.get(BASE).json()
    return conversation


def detail(client, conversation_id):
    response = client.get(f"{BASE}/{conversation_id}")
    assert response.status_code == 200, response.text
    return response.json()


def act(client, conversation_id, action, body=None):
    return client.post(f"{BASE}/{conversation_id}/{action}", json=body)


def reply(client, conversation_id, body="Hello from us"):
    return act(client, conversation_id, "reply", {"text": body})


def rows(tenant_id, sql):
    with tenant_session(tenant_id, "system") as context:
        return [tuple(r) for r in context.db.execute(text(sql)).all()]


def join(client, outbox, login, email, role):
    """Invite someone and have them accept. Leaves the owner signed in."""
    client.post("/api/v1/tenant/invitations", json={"email": email, "role": role})
    token = outbox[-1][2].split("token=")[1].split()[0]
    client.cookies.clear()
    body = {"token": token, "full_name": email.split("@")[0], "password": PASSWORD}
    assert client.post("/api/v1/auth/accept-invitation", json=body).status_code < 300
    login()


def user_id(client):
    return client.get("/api/v1/auth/me").json()["user"]["id"]


def test_a_reply_is_sent_takes_the_conversation_and_stops_the_assistant(client, jobs, meta, llm, shop):
    make_agent(shop)
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    llm.requests.clear()

    response = reply(client, conversation)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "human_active"
    assert response.json()["assignee"]["id"] == user_id(client)
    drain(jobs)
    sent = detail(client, conversation)["messages"][-1]
    assert (sent["text_body"], sent["source"], sent["provider_status"]) == ("Hello from us", "human", "accepted")
    assert sent["sent_by"] == "Asha"
    receive(client, jobs, "m2", "Another question")
    assert llm.requests == []


def test_history_is_one_thread_oldest_first_and_keeps_the_newest_when_cut(client, jobs, shop):
    now = int(time.time())
    receive(client, jobs, "m1", "first", at=now - 100)
    receive(client, jobs, "m2", "second", at=now - 50)
    conversation = only(client)["id"]
    reply(client, conversation, "third")

    body = detail(client, conversation)

    assert [m["text_body"] for m in body["messages"]] == ["first", "second", "third"]
    assert body["total_messages"] == 3
    newest = client.get(f"{BASE}/{conversation}", params={"limit": 2}).json()
    assert [m["text_body"] for m in newest["messages"]] == ["second", "third"]


def test_unread_counts_customer_messages_until_opened(client, jobs, shop):
    receive(client, jobs, "m1")
    receive(client, jobs, "m2")
    conversation = only(client)
    assert conversation["unread"] == 2
    assert conversation["last_text"] == "When do you open?"

    assert act(client, conversation["id"], "read").status_code == 204

    assert only(client)["unread"] == 0


def test_a_handoff_by_the_assistant_records_why_and_emails_the_staff(client, jobs, llm, outbox, login, shop):
    make_agent(shop)
    join(client, outbox, login, "agent@example.com", "agent")
    join(client, outbox, login, "viewer@example.com", "viewer")
    outbox.clear()
    llm.decision = {"intent": "complaint", "action": "handoff", "reply_text": "x", "handoff_reason": "upset"}

    receive(client, jobs, "m1", "This is unacceptable")

    conversation = only(client)
    assert (conversation["status"], conversation["handoff_reason"]) == ("human_required", "complaint")
    assert sorted(to for to, _, _ in outbox) == ["agent@example.com", OWNER]
    mail = " ".join(subject + body for _, subject, body in outbox)
    assert "unacceptable" not in mail and "919800000001" not in mail
    assert "/inbox" in mail


def test_staff_can_take_over_and_hand_back(client, jobs, llm, outbox, shop):
    make_agent(shop)
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    llm.requests.clear()
    outbox.clear()

    taken = act(client, conversation, "handoff").json()
    assert (taken["status"], taken["handoff_reason"]) == ("human_required", "staff")
    receive(client, jobs, "m2")
    assert llm.requests == [] and outbox == []

    back = act(client, conversation, "resume-ai").json()
    assert (back["status"], back["handoff_reason"], back["assignee"]) == ("open", None, None)
    receive(client, jobs, "m3")
    assert len(llm.requests) == 1


def test_resolving_ends_it_and_the_next_message_starts_a_new_one(client, jobs, llm, shop):
    make_agent(shop)
    receive(client, jobs, "m1")
    first = only(client)["id"]
    reply(client, first)

    assert act(client, first, "resolve").json()["status"] == "resolved"

    assert reply(client, first).json()["code"] == "conversation_closed"
    llm.requests.clear()
    receive(client, jobs, "m2")
    assert len(llm.requests) == 1
    assert sorted(c["status"] for c in client.get(BASE).json()) == ["ai_active", "resolved"]


def test_a_takeover_while_the_model_is_thinking_wins(client, jobs, llm, shop):
    make_agent(shop)
    receive(client, jobs, "m1", run=False)
    jobs.run()  # stores the message and queues the run
    conversation = only(client)["id"]
    llm.during_call = lambda: reply(client, conversation, "I have this")

    drain(jobs)

    assert only(client)["status"] == "human_active"
    assert rows(shop, "select text_body from messages where direction = 'outbound'") == [("I have this",)]


def test_the_assistant_holds_the_row_while_it_writes(client, jobs, shop, monkeypatch):
    """Without this a takeover between its last check and its write would be overwritten."""
    make_agent(shop)
    receive(client, jobs, "m1", run=False)
    jobs.run()
    blocked = []
    real = runtime._finish

    def finish(context, run, conversation, output):
        with tenant_session(shop, "system") as other:
            other.db.execute(text("set local lock_timeout = '300ms'"))
            try:
                other.db.execute(text("update conversations set status = 'human_active'"))
            except OperationalError:
                blocked.append(True)
        real(context, run, conversation, output)

    monkeypatch.setattr(runtime, "_finish", finish)
    jobs.run()

    assert blocked == [True]


def test_only_one_of_two_people_gets_to_reply(client, jobs, outbox, login, shop):
    join(client, outbox, login, "one@example.com", "agent")
    join(client, outbox, login, "two@example.com", "agent")
    receive(client, jobs, "m1")
    login("one@example.com")
    conversation = only(client)["id"]
    assert reply(client, conversation).status_code == 200

    login("two@example.com")
    refused = reply(client, conversation)

    assert (refused.status_code, refused.json()["code"]) == (409, "assigned_to_another")
    assert "one" in refused.json()["message"]
    me = user_id(client)
    assert act(client, conversation, "assign", {"user_id": me}).status_code == 409
    assert act(client, conversation, "assign", {"user_id": None}).status_code == 409
    login()  # the owner may step in
    assert act(client, conversation, "assign", {"user_id": user_id(client)}).status_code == 200
    assert reply(client, conversation).status_code == 200


def test_assignment_is_limited_to_staff_who_may_reply(client, jobs, outbox, login, shop, register):
    join(client, outbox, login, "agent@example.com", "agent")
    join(client, outbox, login, "viewer@example.com", "viewer")
    stranger = register("rival@example.com", "Rival")["user_id"]
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    staff = client.get(f"{BASE}/staff").json()
    assert sorted(s["name"] for s in staff) == ["Asha", "agent"]
    agent = next(s["id"] for s in staff if s["name"] == "agent")

    assert act(client, conversation, "assign", {"user_id": agent}).json()["assignee"]["name"] == "agent"
    login("viewer@example.com")
    viewer = user_id(client)
    login()
    for outsider in (viewer, stranger):
        refused = act(client, conversation, "assign", {"user_id": outsider})
        assert (refused.status_code, refused.json()["code"]) == (422, "not_staff")

    login("agent@example.com")
    assert client.get(f"{BASE}/staff").status_code == 403
    assert act(client, conversation, "assign", {"user_id": None}).json()["assignee"] is None
    assert act(client, conversation, "assign", {"user_id": user_id(client)}).status_code == 200


def test_a_removed_member_does_not_keep_a_conversation(client, jobs, outbox, login, shop):
    join(client, outbox, login, "gone@example.com", "agent")
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    staff = client.get(f"{BASE}/staff").json()
    gone = next(s["id"] for s in staff if s["name"] == "gone")
    act(client, conversation, "assign", {"user_id": gone})
    member = next(m for m in client.get("/api/v1/tenant/members").json() if m["email"] == "gone@example.com")
    assert client.delete(f"/api/v1/tenant/members/{member['id']}").status_code < 300

    assert only(client)["assignee"] is None
    assert reply(client, conversation).status_code == 200


@pytest.mark.parametrize(
    "setup, code",
    [
        ("update messages set created_at = now() - interval '25 hours'", "window_closed"),
        ("update contacts set consent_status = 'opted_out'", "recipient_opted_out"),
        ("update whatsapp_accounts set connection_status = 'disconnected'", "whatsapp_disconnected"),
    ],
)
def test_a_reply_that_cannot_be_delivered_is_refused(client, jobs, shop, setup, code):
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    with tenant_session(shop, "system") as context:
        context.db.execute(text(setup))
        context.db.commit()

    response = reply(client, conversation)

    assert (response.status_code, response.json()["code"]) == (409, code)
    assert rows(shop, "select count(*) from messages where direction = 'outbound'") == [(0,)]
    assert only(client)["status"] == "open"


def test_the_screen_is_told_whether_a_reply_is_possible(client, jobs, shop):
    receive(client, jobs, "m1", at=int(time.time()) - 25 * 3600)

    assert detail(client, only(client)["id"])["reply_blocked"] == "window_closed"


def test_a_failed_send_shows_in_the_thread(client, jobs, meta, shop):
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    meta.error = (400, 131026)

    reply(client, conversation)
    drain(jobs)

    sent = detail(client, conversation)["messages"][-1]
    assert (sent["provider_status"], sent["error_code"]) == ("failed", "131026")


@pytest.mark.parametrize("body", ["", "   ", "x" * 4097])
def test_an_empty_or_huge_reply_is_refused(client, jobs, shop, body):
    receive(client, jobs, "m1")

    assert reply(client, only(client)["id"], body).status_code == 422


def test_notes_stay_inside_the_business(client, jobs, meta, llm, shop):
    make_agent(shop)
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    before = len(meta.requests)

    assert act(client, conversation, "notes", {"body": "Prefers mornings"}).status_code == 201

    drain(jobs)
    [note] = detail(client, conversation)["notes"]
    assert (note["body"], note["author"]) == ("Prefers mornings", "Asha")
    assert len(meta.requests) == before
    receive(client, jobs, "m2")
    assert "Prefers mornings" not in str(llm.requests[-1])


def test_filters_and_search(client, jobs, shop):
    receive(client, jobs, "m1")
    post_webhook(
        client,
        "111",
        contacts=[profile("Ravi 100%", "919811111111", "IN.2")],
        messages=[text_message("m2", "hi", sender="919811111111", user_id="IN.2", at=int(time.time()))],
    )
    drain(jobs)
    names = lambda **params: sorted(  # noqa: E731
        c["contact"]["display_name"] for c in client.get(BASE, params=params).json()
    )
    ravi = next(c["id"] for c in client.get(BASE).json() if c["contact"]["display_name"] == "Ravi 100%")
    reply(client, ravi)

    assert names(status="human_active") == ["Ravi 100%"]
    assert names(assigned="me") == ["Ravi 100%"]
    assert names(assigned="none") == ["Asha"]
    assert names(q="rav") == ["Ravi 100%"]
    assert names(q="9811111") == ["Ravi 100%"]
    assert names(q="%") == ["Ravi 100%"]
    assert names(q="_") == []
    assert client.get(BASE, params={"status": "nonsense"}).status_code == 422


def test_another_business_can_touch_nothing(client, jobs, register, login, shop):
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    act(client, conversation, "notes", {"body": "private"})
    register("rival@example.com", "Rival")
    login("rival@example.com")

    assert client.get(f"{BASE}/{conversation}").status_code == 404
    for action, body in [
        ("reply", {"text": "hi"}),
        ("assign", {"user_id": None}),
        ("resolve", None),
        ("read", None),
        ("notes", {"body": "x"}),
        ("handoff", None),
        ("resume-ai", None),
    ]:
        assert act(client, conversation, action, body).status_code == 404, action


def test_actions_are_audited_without_message_text(client, jobs, shop):
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    reply(client, conversation, "secret words")
    act(client, conversation, "assign", {"user_id": None})
    act(client, conversation, "resolve")

    found = rows(shop, "select action, metadata::text from audit_logs where resource_type = 'conversation'")

    assert {a for a, _ in found} >= {"conversation.reply", "conversation.assigned", "conversation.resolved"}
    assert "secret words" not in str(found)


def test_a_viewer_can_do_nothing(client, jobs, outbox, login, shop):
    join(client, outbox, login, "viewer@example.com", "viewer")
    receive(client, jobs, "m1")
    conversation = only(client)["id"]
    login("viewer@example.com")

    assert client.get(f"{BASE}/{conversation}").status_code == 403
    assert reply(client, conversation).status_code == 403
    assert act(client, conversation, "notes", {"body": "x"}).status_code == 403
