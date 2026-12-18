import json

import httpx
import pytest

from app.integrations.meta_whatsapp.client import MetaClient, MetaError

TOKEN = "EAAG-very-secret-token"


def client(handler):
    return MetaClient(TOKEN, transport=httpx.MockTransport(handler))


def sent_ok(seen):
    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"messaging_product": "whatsapp", "messages": [{"id": "wamid.1"}]})

    return handler


def test_text_is_sent_to_the_versioned_endpoint_with_the_token_in_a_header():
    seen: list[httpx.Request] = []

    message_id = client(sent_ok(seen)).send_text("555", "+919800000001", "Hello")

    assert message_id == "wamid.1"
    assert str(seen[0].url) == "https://graph.facebook.com/v27.0/555/messages"
    assert seen[0].headers["Authorization"] == f"Bearer {TOKEN}"
    body = json.loads(seen[0].content)
    assert (body["type"], body["to"], body["text"]["body"]) == ("text", "+919800000001", "Hello")


def test_a_template_carries_its_language_and_parameters():
    seen: list[httpx.Request] = []

    client(sent_ok(seen)).send_template("555", "+919800000001", "booking_reminder", "en_US", ["Asha", "5 pm"])

    template = json.loads(seen[0].content)["template"]
    assert (template["name"], template["language"]) == ("booking_reminder", {"code": "en_US"})
    assert [p["text"] for p in template["components"][0]["parameters"]] == ["Asha", "5 pm"]


@pytest.mark.parametrize(
    "status, code, kind, retryable",
    [
        (401, 190, "token_invalid", False),
        (401, 0, "token_invalid", False),
        (429, 130429, "rate_limited", True),
        (400, 131047, "outside_window", False),
        (400, 100, "rejected", False),
        (503, None, "unavailable", True),
    ],
)
def test_provider_errors_are_classified_without_leaking_the_token(status, code, kind, retryable):
    def handler(request):
        error = {"message": f"bad {TOKEN}", "code": code} if code is not None else {}
        return httpx.Response(status, json={"error": error})

    with pytest.raises(MetaError) as raised:
        client(handler).send_text("555", "+919800000001", "Hello")

    assert (raised.value.kind, raised.value.code, raised.value.retryable) == (kind, code, retryable)
    assert TOKEN not in f"{raised.value!r} {raised.value}"


@pytest.mark.parametrize(
    "failure", [httpx.ConnectTimeout("slow"), httpx.Response(200, text="<html>"), httpx.Response(200, json={})]
)
def test_timeouts_and_nonsense_replies_are_unavailable(failure):
    def handler(request):
        if isinstance(failure, Exception):
            raise failure
        return failure

    with pytest.raises(MetaError) as raised:
        client(handler).send_text("555", "+919800000001", "Hello")

    assert raised.value.kind == "unavailable"


@pytest.mark.parametrize("number_id", ["../me", "555/x", "", "5?a=1"])
def test_an_id_that_is_not_a_number_is_never_put_in_the_url(number_id):
    with pytest.raises(MetaError):
        client(lambda request: pytest.fail("must not call")).get_phone_number(number_id)


def test_the_number_is_looked_up_with_the_fields_we_need():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"id": "555", "display_phone_number": "+1 555", "verified_name": "Asha"})

    assert client(handler).get_phone_number("555")["verified_name"] == "Asha"
    assert seen[0].url.params["fields"] == "display_phone_number,verified_name,quality_rating"
