"""The only code that talks to Meta's WhatsApp Cloud API."""

import re
from typing import Any

import httpx

from app.core.config import settings

_KINDS = {
    0: "token_invalid",
    190: "token_invalid",
    4: "rate_limited",
    80007: "rate_limited",
    130429: "rate_limited",
    131048: "rate_limited",
    131056: "rate_limited",
    131047: "outside_window",
}
# Tests put a fake here.
default_transport: httpx.BaseTransport | None = None
_RETRYABLE = {"rate_limited", "unavailable"}


class MetaError(Exception):
    """Deliberately carries no provider message: it may echo the request."""

    def __init__(self, kind: str, code: int | None = None, ambiguous: bool = False):
        super().__init__(f"{kind} (code {code})")
        self.kind, self.code, self.retryable = kind, code, kind in _RETRYABLE and not ambiguous
        # The request may have been acted on: sending it again could message someone twice.
        self.ambiguous = ambiguous


class MetaClient:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        self._options: dict[str, Any] = {
            "base_url": f"{settings.meta_graph_api_base_url}/{settings.meta_graph_api_version}/",
            "headers": {"Authorization": f"Bearer {token}"},
            "timeout": 10,
            "transport": transport or default_transport,
        }

    def _call(self, method: str, number_id: str, suffix: str = "", **kwargs: Any) -> dict:
        # The id goes into the URL, so nothing but digits is allowed.
        if not re.fullmatch(r"\d{1,64}", number_id):
            raise MetaError("rejected")
        try:
            with httpx.Client(**self._options) as http:
                response = http.request(method, f"{number_id}{suffix}", **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            raise MetaError("unavailable") from None  # nothing left this machine
        except httpx.HTTPError:
            raise MetaError("unavailable", ambiguous=True) from None
        try:
            data = response.json()
        except ValueError:
            raise MetaError("unavailable", ambiguous=response.status_code < 500) from None
        if response.is_success:
            return data
        error = data.get("error", {}) if isinstance(data, dict) else {}
        code = error.get("code")
        kind = _KINDS.get(code) if code is not None else None
        raise MetaError(kind or ("unavailable" if response.status_code >= 500 else "rejected"), code)

    def _send(self, number_id: str, to: str, message: dict) -> str:
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to} | message
        data = self._call("POST", number_id, "/messages", json=body)
        try:
            return data["messages"][0]["id"]
        except (KeyError, IndexError, TypeError):
            raise MetaError("unavailable", ambiguous=True) from None

    def send_text(self, phone_number_id: str, to: str, body: str) -> str:
        return self._send(phone_number_id, to, {"type": "text", "text": {"body": body}})

    def send_template(self, phone_number_id: str, to: str, name: str, language: str, parameters: list[str]) -> str:
        template: dict[str, Any] = {"name": name, "language": {"code": language}}
        if parameters:
            values = [{"type": "text", "text": p} for p in parameters]
            template["components"] = [{"type": "body", "parameters": values}]
        return self._send(phone_number_id, to, {"type": "template", "template": template})

    def subscribe_app(self, waba_id: str) -> None:
        """Ask Meta to send this business account's events to the app the token belongs to."""
        self._call("POST", waba_id, "/subscribed_apps")

    def get_phone_number(self, phone_number_id: str) -> dict:
        fields = "display_phone_number,verified_name,quality_rating"
        return self._call("GET", phone_number_id, params={"fields": fields})
