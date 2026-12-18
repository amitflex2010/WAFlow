import hashlib
import hmac
import json

import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.context import tenant_session
from app.services import whatsapp

URL = "/api/v1/webhooks/meta/whatsapp"


def signed(client, body, secret="test-app-secret"):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post(URL, content=raw, headers={"X-Hub-Signature-256": signature})


def change(number, **value):
    value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": number}} | value
    return {"id": "900", "changes": [{"field": "messages", "value": value}]}


def body(*entries):
    return {"object": "whatsapp_business_account", "entry": list(entries)}


def message(message_id, sender=True):
    base = {"id": message_id, "type": "text", "text": {"body": "hi"}, "from_user_id": "IN.1"}
    return base | ({"from": "919800000001"} if sender else {})


def stored(owner_engine):
    with owner_engine.connect() as connection:
        return connection.execute(text("select * from webhook_events order by dedupe_key")).all()


@pytest.fixture
def numbers(two_tenants, meta):
    for name, number in (("a", "111"), ("b", "222")):
        with tenant_session(two_tenants[name][0], "system") as context:
            whatsapp.connect(context, "900", number, "t")
    return {name: two_tenants[name][0] for name in ("a", "b")}


def test_meta_can_verify_the_endpoint(client):
    query = {"hub.mode": "subscribe", "hub.verify_token": "test-verify-token", "hub.challenge": "12345"}

    response = client.get(URL, params=query)

    assert (response.status_code, response.text) == (200, "12345")
    assert client.get(URL, params=query | {"hub.verify_token": "wrong"}).status_code == 403


@pytest.mark.parametrize("header", [None, "sha256=00", "sha1=abc", "sha256=é"])
def test_an_unsigned_or_wrongly_signed_body_is_refused(client, owner_engine, header):
    headers = {} if header is None else {"X-Hub-Signature-256": header.encode("latin-1")}

    response = client.post(URL, content=b"{}", headers=headers)

    assert response.status_code == 401
    assert stored(owner_engine) == []


def test_the_signature_is_over_the_exact_bytes(client, numbers):
    raw = json.dumps(body(change("111", messages=[message("m1")]))).encode()
    signature = "sha256=" + hmac.new(b"test-app-secret", raw, hashlib.sha256).hexdigest()

    response = client.post(URL, content=raw + b" ", headers={"X-Hub-Signature-256": signature})

    assert response.status_code == 401


def test_without_a_configured_secret_everything_is_refused(client, monkeypatch):
    monkeypatch.setattr(settings, "meta_app_secret", "")
    monkeypatch.setattr(settings, "meta_verify_token", "")

    assert signed(client, body(), secret="").status_code == 401
    query = {"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"}
    assert client.get(URL, params=query).status_code == 403


def test_each_tenants_events_are_filed_under_it(client, numbers, owner_engine):
    response = signed(
        client,
        body(change("111", messages=[message("m1", sender=False)]), change("222", messages=[message("m2")])),
    )

    assert response.status_code == 200
    assert [(r.dedupe_key, r.tenant_id, r.processing_status) for r in stored(owner_engine)] == [
        ("msg:m1", numbers["a"], "received"),
        ("msg:m2", numbers["b"], "received"),
    ]
    with tenant_session(numbers["a"], "system") as context:
        payload = context.db.execute(text("select payload from webhook_events")).scalar_one()
        assert payload["messages"][0]["id"] == "m1"


def test_retries_do_not_duplicate_and_each_status_is_its_own_event(client, numbers, owner_engine):
    first = body(change("111", messages=[message("m1")], statuses=[{"id": "o1", "status": "sent"}]))
    later = body(change("111", statuses=[{"id": "o1", "status": "sent"}, {"id": "o1", "status": "read"}]))

    assert [signed(client, b).status_code for b in (first, first, later)] == [200, 200, 200]

    assert [r.dedupe_key for r in stored(owner_engine)] == ["msg:m1", "status:o1:read", "status:o1:sent"]


def test_an_unknown_number_is_kept_but_belongs_to_nobody(client, numbers, owner_engine):
    assert signed(client, body(change("999", messages=[message("m9")]))).status_code == 200

    row = stored(owner_engine)[0]
    assert (row.tenant_id, row.processing_status) == (None, "unresolved")


@pytest.mark.parametrize(
    "payload, status",
    [
        (b"not json", 400),
        (b"[1]", 400),
        (b'{"entry": "x"}', 200),
        (b'{"entry": [{"changes": [null]}]}', 200),
        (b'{"entry": [{"changes": [{"field": "x", "value": {"a": "\\u0000"}}]}]}', 200),
    ],
)
def test_odd_but_signed_bodies_do_not_crash(client, payload, status):
    assert signed(client, payload).status_code == status


def test_a_body_over_three_megabytes_is_refused(client):
    assert signed(client, b" " * (3 * 1024 * 1024 + 1)).status_code == 413
