import hashlib
import hmac
import json

URL = "/api/v1/webhooks/meta/whatsapp"


def post_webhook(client, number, **value):
    value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": number}} | value
    body = {"entry": [{"id": "900", "changes": [{"field": "messages", "value": value}]}]}
    raw = json.dumps(body).encode()
    signature = "sha256=" + hmac.new(b"test-app-secret", raw, hashlib.sha256).hexdigest()
    response = client.post(URL, content=raw, headers={"X-Hub-Signature-256": signature})
    assert response.status_code == 200, response.text


def text_message(message_id, body="hi", sender="919800000001", user_id="IN.1", at=1_800_000_000, **extra):
    """Shaped like a real Cloud API message: `from` has no plus sign."""
    message = {"id": message_id, "type": "text", "text": {"body": body}, "timestamp": str(at), "from_user_id": user_id}
    if sender:
        message["from"] = sender
    return message | extra


def profile(name="Asha", wa_id="919800000001", user_id="IN.1"):
    return {"profile": {"name": name}, "wa_id": wa_id, "user_id": user_id}
