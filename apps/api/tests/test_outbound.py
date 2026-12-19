import httpx
import pytest
from inbound_helpers import post_webhook, text_message
from sqlalchemy import text

from app.core.context import tenant_session
from app.integrations.meta_whatsapp import client as meta_client
from app.services import outbound, whatsapp

TO = "+919800000001"


@pytest.fixture
def account(two_tenants, meta):
    with tenant_session(two_tenants["a"][0], "system") as context:
        return two_tenants["a"][0], whatsapp.connect(context, "900", "111", "EAAG-secret").id


def queue(account, body="Hello", to=TO):
    tenant_id, account_id = account
    with tenant_session(tenant_id, "system") as context:
        return outbound.queue_message(context, account_id, to, body, None).id


def sql(account, statement):
    with tenant_session(account[0], "system") as context:
        result = context.db.execute(text(statement))
        rows = [] if statement.startswith("update") else result.all()
        context.db.commit()
        return rows


def messages(account):
    rows = sql(account, "select * from messages where direction = 'outbound' order by created_at, id")
    return [(r.text_body, r.provider_status, r.error_code, r.attempts) for r in rows]


def due_now(account):
    sql(account, "update messages set next_attempt_at = now() where provider_status = 'queued'")


def sends(meta):
    return [r for r in meta.requests if r.url.path.endswith("/messages")]


def fail_sends(monkeypatch, exception):
    def handler(request):
        raise exception

    monkeypatch.setattr(meta_client, "default_transport", httpx.MockTransport(handler))


def test_a_message_is_queued_then_sent_in_order(account, jobs, meta):
    queue(account, "one")
    queue(account, "two")
    assert [m[1] for m in messages(account)] == ["queued", "queued"]
    assert sends(meta) == []

    jobs.run()

    assert [m[:2] for m in messages(account)] == [("one", "accepted"), ("two", "accepted")]
    assert [b"one" in r.content for r in sends(meta)] == [True, False]
    assert len(sql(account, "select distinct provider_message_id from messages")) == 2


def test_a_transient_failure_is_retried_and_holds_back_later_messages(account, jobs, meta):
    meta.error = (429, 130429)
    queue(account, "one")
    queue(account, "two")
    jobs.run()

    assert [m[1:] for m in messages(account)] == [("queued", None, 1), ("queued", None, 0)]
    assert len(sends(meta)) == 1

    meta.error = None
    due_now(account)
    jobs.run()

    assert [m[1] for m in messages(account)] == ["accepted", "accepted"]


def test_retries_end(account, jobs, meta):
    meta.error = (503, 1)
    queue(account)
    for _ in range(5):
        jobs.run()
        due_now(account)

    assert messages(account) == [("Hello", "failed", "1", 5)]
    assert jobs.queued == []


def test_a_permanent_error_fails_at_once_and_the_next_message_still_goes(account, jobs, meta):
    meta.error = (400, 131047)
    queue(account, "one")
    jobs.run()
    meta.error = None
    queue(account, "two")
    jobs.run()

    assert [m[1:3] for m in messages(account)] == [("failed", "131047"), ("accepted", None)]


def test_a_dead_token_marks_the_account(account, jobs, meta):
    meta.error = (401, 190)
    queue(account)
    jobs.run()

    assert messages(account)[0][1:3] == ("failed", "190")
    assert sql(account, "select connection_status from whatsapp_accounts")[0][0] == "token_invalid"


def test_a_timeout_after_sending_is_not_retried(account, jobs, monkeypatch):
    queue(account)
    fail_sends(monkeypatch, httpx.ReadTimeout("slow"))
    jobs.run()

    assert messages(account) == [("Hello", "failed", "outcome_unknown", 1)]


def test_a_failure_to_connect_is_retried(account, jobs, monkeypatch):
    queue(account)
    fail_sends(monkeypatch, httpx.ConnectTimeout("down"))
    jobs.run()

    assert messages(account) == [("Hello", "queued", None, 1)]


def test_a_message_left_sending_by_a_dead_worker_is_not_sent_again(account, jobs, meta):
    queue(account, "one")
    queue(account, "two")
    sql(account, "update messages set provider_status = 'sending' where text_body = 'one'")

    jobs.run()

    assert [m[1:3] for m in messages(account)] == [("failed", "outcome_unknown"), ("accepted", None)]
    assert len(sends(meta)) == 1


def test_two_workers_on_one_conversation_send_each_message_once(account, jobs, meta):
    from concurrent.futures import ThreadPoolExecutor

    for index in range(3):
        queue(account, f"m{index}")
    tenant_id = account[0]
    conversation_id = jobs.queued[0][1][0]

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: outbound.deliver(tenant_id, conversation_id), range(4)))

    assert [m[1] for m in messages(account)] == ["accepted"] * 3
    assert len(sends(meta)) == 3


def test_opting_out_refuses_new_messages_and_stops_queued_ones(account, client, jobs, meta):
    queue(account)
    post_webhook(client, "111", messages=[text_message("m1", "stop", sender=TO[1:])])
    jobs.queued.sort(key=lambda job: job[0] != "inbound.process_event")
    jobs.run()

    assert messages(account)[0][1:3] == ("failed", "recipient_opted_out")
    assert sends(meta) == []
    with pytest.raises(Exception, match="opted out"):
        queue(account)


def test_a_status_that_arrived_first_is_applied_when_the_send_is_recorded(account, client, jobs, meta):
    queue(account)
    wamid = f"wamid.{len(meta.requests) + 1}"
    post_webhook(client, "111", statuses=[{"id": wamid, "status": "delivered"}])
    jobs.queued.sort(key=lambda job: job[0] != "inbound.process_event")
    jobs.run()

    assert messages(account)[0][1] == "delivered"


def test_a_contact_without_a_number_fails_visibly_and_blocks_nothing(account, jobs, meta):
    queue(account, "one")
    with tenant_session(account[0], "system") as context:
        context.db.execute(text("update contacts set phone_e164 = null, provider_user_id = 'IN.1'"))
        context.db.commit()

    jobs.run()

    assert messages(account)[0][1:3] == ("failed", "no_recipient")
    assert sends(meta) == []
    assert jobs.queued == []
