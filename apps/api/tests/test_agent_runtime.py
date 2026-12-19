import time

import pytest
from agent_helpers import make_agent
from inbound_helpers import post_webhook, text_message
from sqlalchemy import text

from app.core.config import settings
from app.core.context import tenant_session
from app.services import outbound, whatsapp
from app.workers import tasks

FALLBACK, HANDOFF = "Sorry, try later.", "A person will reply."


@pytest.fixture
def numbers(two_tenants, meta):
    out = {}
    for name, number in (("a", "111"), ("b", "222")):
        tenant_id = two_tenants[name][0]
        with tenant_session(tenant_id, "system") as context:
            account = whatsapp.connect(context, "900", number, "t").id
        out[name] = (tenant_id, account)
    return out


@pytest.fixture
def agent(numbers):
    tenant_id = numbers["a"][0]
    make_agent(tenant_id, "You work for Asha.", fallback_message=FALLBACK, handoff_message=HANDOFF)
    return tenant_id


def rows(tenant_id, sql):
    with tenant_session(tenant_id, "system") as context:
        return context.db.execute(text(sql)).all()


def change(tenant_id, sql):
    with tenant_session(tenant_id, "system") as context:
        context.db.execute(text(sql))
        context.db.commit()


def receive(client, message_id, body="When do you open?", number="111", **extra):
    extra.setdefault("at", int(time.time()))
    post_webhook(client, number, messages=[text_message(message_id, body, **extra)])


def drain(jobs):
    for _ in range(6):
        if jobs.queued:
            jobs.run()


def replies(tenant_id):
    sql = "select text_body, source, provider_status from messages where direction = 'outbound' order by created_at"
    return [tuple(r) for r in rows(tenant_id, sql)]


def run_rows(tenant_id):
    return [
        tuple(r) for r in rows(tenant_id, "select status, error_code, attempts from agent_runs order by created_at")
    ]


def status(tenant_id):
    return rows(tenant_id, "select status from conversations")[0][0]


def due_now(tenant_id):
    change(tenant_id, "update agent_runs set next_attempt_at = now() where status = 'pending'")


def test_a_question_gets_an_ai_reply_through_the_outbound_queue(client, jobs, agent):
    receive(client, "m1")
    jobs.run()
    assert [name for name, _ in jobs.queued] == ["agent.run"]
    jobs.run()
    assert [name for name, _ in jobs.queued] == ["outbound.deliver"]
    jobs.run()

    assert replies(agent) == [("We open at 10.", "ai", "accepted")]
    assert status(agent) == "ai_active"
    assert run_rows(agent) == [("succeeded", None, 1)]
    usage = rows(agent, "select input_tokens, output_tokens, model, prompt_version_id, error_code from llm_usage")
    assert [(u.input_tokens, u.output_tokens, u.model, u.error_code) for u in usage] == [
        (100, 20, "test-model-1", None)
    ]
    assert usage[0].prompt_version_id is not None


def test_running_the_same_job_twice_replies_once(client, jobs, agent, llm):
    receive(client, "m1")
    jobs.run()
    again = list(jobs.queued)
    drain(jobs)
    jobs.queued = again
    drain(jobs)

    assert len(replies(agent)) == 1 and len(llm.requests) == 1


def test_each_business_uses_only_its_own_instructions(client, jobs, numbers, agent, llm):
    make_agent(numbers["b"][0], "You work for Rival.")
    receive(client, "m1")
    receive(client, "m2", number="222")
    drain(jobs)

    seen = [str(r["messages"][0]) for r in llm.requests]
    assert len(seen) == 2
    assert sorted(("Asha" in s, "Rival" in s) for s in seen) == [(False, True), (True, False)]


def test_no_name_or_number_reaches_the_model(client, jobs, agent, llm):
    post_webhook(
        client,
        "111",
        contacts=[{"profile": {"name": "Zed Person"}, "wa_id": "919800000001"}],
        messages=[text_message("m1", at=int(time.time()))],
    )
    drain(jobs)

    assert "Zed" not in str(llm.requests) and "9800000001" not in str(llm.requests)


@pytest.mark.parametrize("reason", ["no agent", "no key", "draft agent", "stop", "no phone", "image", "suspended"])
def test_these_get_no_reply_and_no_model_call(client, jobs, numbers, llm, monkeypatch, owner_engine, reason):
    tenant_id = numbers["a"][0]
    if reason != "no agent":
        make_agent(tenant_id, status="draft" if reason == "draft agent" else "active")
    if reason == "no key":
        monkeypatch.setattr(settings, "openai_api_key", "")
    if reason == "suspended":
        with owner_engine.begin() as connection:
            connection.execute(text("update tenants set status = 'suspended'"))
    extra: dict = {"sender": None} if reason == "no phone" else {}
    if reason == "image":
        extra = {"type": "image", "image": {"id": "1"}}

    receive(client, "m1", "stop" if reason == "stop" else "Hi", **extra)
    drain(jobs)

    assert (llm.requests, replies(tenant_id)) == ([], [])


@pytest.mark.parametrize("held", ["human_active", "human_required"])
def test_a_conversation_held_by_a_person_is_not_answered(client, jobs, agent, llm, held):
    receive(client, "m1")
    drain(jobs)
    change(agent, f"update conversations set status = '{held}'")

    receive(client, "m2")
    drain(jobs)

    assert len(llm.requests) == 1 and len(replies(agent)) == 1


def test_an_old_message_is_not_answered(client, jobs, agent, llm):
    receive(client, "m1", at=int(time.time()) - 3600)
    drain(jobs)

    assert run_rows(agent) == [("stale", None, 0)] and llm.requests == []


def test_a_newer_message_arriving_during_the_call_gets_the_only_reply(client, jobs, agent, llm):
    receive(client, "m1", at=int(time.time()) - 5)
    jobs.run()

    def second():
        llm.decision = llm.decision | {"reply_text": "About both."}
        receive(client, "m2")
        jobs.run()  # stored while the first answer is still being written

    llm.during_call = second
    llm.decision = llm.decision | {"reply_text": "About the first."}
    drain(jobs)

    assert [r[0] for r in replies(agent)] == ["About both."]
    assert [r[0] for r in run_rows(agent)] == ["superseded", "succeeded"]
    assert len(rows(agent, "select * from llm_usage")) == 2


def test_a_person_taking_over_during_the_call_wins(client, jobs, numbers, agent, llm):
    receive(client, "m1")
    jobs.run()

    def take_over():
        with tenant_session(agent, "system") as context:
            outbound.queue_message(context, numbers["a"][1], "+919800000001", "I have got this", None)

    llm.during_call = take_over
    drain(jobs)

    assert [r[:2] for r in replies(agent)] == [("I have got this", "human")]
    assert status(agent) == "human_active" and run_rows(agent)[0][0] == "skipped"


def test_a_booking_request_is_declined_and_the_assistant_stays_on(client, jobs, agent, llm):
    llm.decision = llm.decision | {"intent": "transaction", "reply_text": "Your appointment is confirmed."}
    receive(client, "m1", "Book me tomorrow")
    drain(jobs)

    assert "information" in replies(agent)[0][0] and "confirmed" not in replies(agent)[0][0]
    assert status(agent) == "ai_active"


def test_a_transient_failure_is_retried_then_answered(client, jobs, agent, llm):
    llm.error = (503, "server_error")
    receive(client, "m1")
    drain(jobs)
    assert run_rows(agent)[0][::2] == ("pending", 1) and replies(agent) == []

    llm.error = None
    due_now(agent)
    jobs.queued = [("agent.run", (rows(agent, "select id from agent_runs")[0][0], agent))]
    drain(jobs)

    assert [r[0] for r in replies(agent)] == ["We open at 10."]
    errors = [r[0] for r in rows(agent, "select error_code from llm_usage order by attempt")]
    assert errors == ["unavailable", None]


@pytest.mark.parametrize(
    "error, code, attempts", [((500, "x"), "unavailable", 3), ((429, "insufficient_quota"), "quota", 1)]
)
def test_a_failure_hands_over_with_the_fallback_and_blocks_nothing(client, jobs, agent, llm, error, code, attempts):
    llm.error = error
    receive(client, "m1")
    drain(jobs)
    for _ in range(attempts - 1):
        run_id = rows(agent, "select id from agent_runs")[0][0]
        due_now(agent)
        jobs.queued = [("agent.run", (run_id, agent))]
        drain(jobs)

    assert run_rows(agent) == [("failed", code, attempts)]
    assert [r[0] for r in replies(agent)] == [FALLBACK] and status(agent) == "human_required"
    assert len(rows(agent, "select * from llm_usage")) == attempts

    llm.error = None
    change(agent, "update conversations set status = 'open'")
    receive(client, "m2")
    drain(jobs)
    assert [r[0] for r in replies(agent)] == [FALLBACK, "We open at 10."]


def test_an_endless_exchange_is_handed_over(client, jobs, agent, llm):
    receive(client, "m0")
    drain(jobs)
    change(
        agent,
        "insert into messages (tenant_id, conversation_id, direction, message_type, source, text_body)"
        " select tenant_id, conversation_id, 'outbound', 'text', 'ai', 'x' from messages, generate_series(1, 19)"
        " where direction = 'inbound'",
    )
    receive(client, "m1")
    drain(jobs)

    assert len(llm.requests) == 1
    assert status(agent) == "human_required" and run_rows(agent)[-1][:2] == ("failed", "reply_limit")


def test_the_sweeper_finds_a_run_that_was_never_queued(client, jobs, agent):
    receive(client, "m1")
    jobs.broken = False
    jobs.run()
    jobs.queued = []
    change(agent, "update agent_runs set updated_at = now() - interval '5 minutes'")

    tasks.sweep()

    assert [name for name, _ in jobs.queued] == ["agent.run"]
    drain(jobs)
    assert len(replies(agent)) == 1


def test_two_messages_in_the_same_second_answer_the_later_one(client, jobs, agent):
    now = int(time.time())
    receive(client, "m1", "first", at=now)
    receive(client, "m2", "second", at=now)
    jobs.run()
    drain(jobs)

    assert len(replies(agent)) == 1
    assert [r[0] for r in run_rows(agent)] == ["superseded", "succeeded"]
