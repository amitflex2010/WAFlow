from concurrent.futures import ThreadPoolExecutor

import pytest
from inbound_helpers import post_webhook, profile, text_message
from sqlalchemy import text

from app.core.context import tenant_session
from app.services import inbound, whatsapp


@pytest.fixture
def numbers(two_tenants, meta):
    for name, number in (("a", "111"), ("b", "222")):
        with tenant_session(two_tenants[name][0], "system") as context:
            whatsapp.connect(context, "900", number, "t")
    return {name: two_tenants[name][0] for name in ("a", "b")}


def rows(tenant_id, sql):
    with tenant_session(tenant_id, "system") as context:
        return context.db.execute(text(sql)).all()


def test_a_message_becomes_a_contact_a_conversation_and_a_message(client, jobs, numbers):
    post_webhook(client, "111", contacts=[profile()], messages=[text_message("m1", "Hello")])

    assert [name for name, _ in jobs.queued] == ["inbound.process_event"]
    jobs.run()

    contact = rows(numbers["a"], "select * from contacts")[0]
    assert (contact.phone_e164, contact.provider_user_id, contact.display_name) == ("+919800000001", "IN.1", "Asha")
    message = rows(numbers["a"], "select * from messages")[0]
    assert (message.direction, message.source, message.message_type, message.text_body) == (
        "inbound",
        "customer",
        "text",
        "Hello",
    )
    assert message.created_at.timestamp() == 1_800_000_000
    conversation = rows(numbers["a"], "select * from conversations")[0]
    assert (conversation.status, conversation.last_message_at) == ("open", message.created_at)
    event = rows(numbers["a"], "select * from webhook_events")[0]
    assert (event.processing_status, event.processed_at is not None) == ("processed", True)


def test_a_redelivered_event_or_job_changes_nothing(client, jobs, numbers):
    for _ in range(2):
        post_webhook(client, "111", messages=[text_message("m1")])
    queued = list(jobs.queued)
    jobs.run()
    jobs.queued = queued
    jobs.run()

    assert len(queued) == 1
    assert len(rows(numbers["a"], "select * from messages")) == 1


def test_a_sender_without_a_phone_number_is_still_one_contact(client, jobs, numbers):
    post_webhook(client, "111", messages=[text_message("m1", sender=None)])
    post_webhook(client, "111", messages=[text_message("m2", sender=None)])
    jobs.run()
    post_webhook(client, "111", messages=[text_message("m3")])
    jobs.run()

    contacts = rows(numbers["a"], "select phone_e164, provider_user_id from contacts")
    assert [tuple(c) for c in contacts] == [("+919800000001", "IN.1")]
    assert len(rows(numbers["a"], "select * from messages")) == 3


def test_a_message_with_no_sender_at_all_is_a_visible_failure(client, jobs, numbers):
    post_webhook(client, "111", messages=[{"id": "m1", "type": "text", "text": {"body": "x"}}])
    jobs.run()

    event = rows(numbers["a"], "select * from webhook_events")[0]
    assert (event.processing_status, event.error_code) == ("failed", "no_sender")


def test_other_types_are_kept_with_their_details(client, jobs, numbers):
    image = text_message("m1", type="image", image={"id": "media-1", "mime_type": "image/jpeg"})
    del image["text"]
    post_webhook(client, "111", messages=[image])
    jobs.run()

    message = rows(numbers["a"], "select * from messages")[0]
    assert (message.message_type, message.text_body, message.metadata["id"]) == ("image", None, "media-1")


def test_each_tenant_gets_its_own_contact_for_the_same_person(client, jobs, numbers):
    post_webhook(client, "111", messages=[text_message("m1")])
    post_webhook(client, "222", messages=[text_message("m2")])
    jobs.run()

    for name, message_id in (("a", "m1"), ("b", "m2")):
        assert [r[0] for r in rows(numbers[name], "select provider_message_id from messages")] == [message_id]
        assert len(rows(numbers[name], "select * from contacts")) == 1


def test_concurrent_messages_share_one_conversation(client, jobs, numbers):
    for index in range(6):
        post_webhook(client, "111", messages=[text_message(f"m{index}", at=1_800_000_000 - index)])
    queued = [ids for _, ids in jobs.queued]

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda ids: inbound.process(ids[1], ids[0]), queued))

    assert len(rows(numbers["a"], "select * from conversations")) == 1
    assert len(rows(numbers["a"], "select * from messages")) == 6
    latest = rows(numbers["a"], "select last_message_at from conversations")[0][0]
    assert latest.timestamp() == 1_800_000_000


@pytest.mark.parametrize("word", ["stop", " STOP ", "Unsubscribe"])
def test_stop_opts_out_and_a_later_start_opts_back_in(client, jobs, numbers, word):
    post_webhook(client, "111", messages=[text_message("m1", word, at=100)])
    jobs.run()
    assert rows(numbers["a"], "select consent_status from contacts")[0][0] == "opted_out"

    post_webhook(client, "111", messages=[text_message("m2", "start", at=200)])
    # An older "stop" that arrives late must not undo it.
    post_webhook(client, "111", messages=[text_message("m3", "stop", at=150)])
    jobs.run()

    assert rows(numbers["a"], "select consent_status from contacts")[0][0] == "opted_in"


def test_a_sentence_containing_stop_is_not_an_opt_out(client, jobs, numbers):
    post_webhook(client, "111", messages=[text_message("m1", "please do not stop")])
    jobs.run()

    assert rows(numbers["a"], "select consent_status from contacts")[0][0] == "unknown"


def test_the_webhook_succeeds_when_the_queue_is_down(client, jobs, numbers):
    jobs.broken = True

    post_webhook(client, "111", messages=[text_message("m1")])

    assert rows(numbers["a"], "select processing_status from webhook_events")[0][0] == "received"


def test_a_failing_event_is_retried_then_given_up_on(client, jobs, numbers, monkeypatch):
    def explode(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(inbound, "_message", explode)
    post_webhook(client, "111", messages=[text_message("m1")])

    for attempt in range(1, 6):
        jobs.run() if jobs.queued else None
        event = rows(numbers["a"], "select * from webhook_events")[0]
        assert event.attempts == attempt

    assert (event.processing_status, event.error_code) == ("failed", "RuntimeError")
    assert jobs.queued == []


def test_events_that_are_not_messages_are_ignored(client, jobs, numbers):
    post_webhook(client, "111", something={"new": True})

    assert jobs.queued == []
    assert rows(numbers["a"], "select processing_status from webhook_events")[0][0] == "ignored"


def test_senders_batched_together_keep_their_own_names(client, jobs, numbers):
    post_webhook(
        client,
        "111",
        contacts=[profile(), profile("Bina", "919800000002", "IN.2")],
        messages=[text_message("m1"), text_message("m2", sender="919800000002", user_id="IN.2")],
    )
    jobs.run()

    names = rows(numbers["a"], "select phone_e164, display_name from contacts order by phone_e164")
    assert [tuple(r) for r in names] == [("+919800000001", "Asha"), ("+919800000002", "Bina")]


def test_one_failed_publish_stops_the_rest_of_the_batch(client, jobs, numbers, monkeypatch):
    from app.workers import queue

    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        return False

    monkeypatch.setattr(queue, "publish", refuse)

    post_webhook(client, "111", messages=[text_message("m1"), text_message("m2"), text_message("m3")])

    assert len(attempts) == 1
    assert len(rows(numbers["a"], "select * from webhook_events")) == 3


def test_an_opt_out_follows_the_person_once_both_identities_are_seen(client, jobs, numbers):
    # First they write without a phone number and say stop; we separately know them by phone.
    post_webhook(client, "111", messages=[text_message("m1", "hi", user_id="IN.other", at=100)])
    post_webhook(client, "111", messages=[text_message("m2", "stop", sender=None, at=200)])
    jobs.run()
    sql = "select consent_status from contacts where phone_e164 = '+919800000001'"
    assert rows(numbers["a"], sql)[0][0] == "unknown"

    # Now one message carries both, which tells us they are the same person.
    post_webhook(client, "111", messages=[text_message("m3", "hello", at=300)])
    jobs.run()

    assert rows(numbers["a"], sql)[0][0] == "opted_out"
