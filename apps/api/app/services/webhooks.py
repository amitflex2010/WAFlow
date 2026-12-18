"""Receiving from Meta: check the signature, split into events, file each under its tenant.

Nothing here logs payloads or numbers.
"""

import hashlib
import hmac
import uuid
from collections.abc import Iterator
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.correlation import correlation_id
from app.core.db import set_context
from app.models.tables import WebhookEvent
from app.workers import queue


def signature_matches(secret: str, body: bytes, header: str) -> bool:
    if not secret:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode("utf-8", "replace"))


def _clean(value: Any) -> Any:
    """PostgreSQL cannot hold NUL characters; refusing would make Meta resend for days."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {_clean(k): _clean(v) for k, v in value.items()}
    return value


def _dicts(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _key(*parts: str) -> str:
    key = ":".join(parts)
    return key if len(key) <= 300 else f"{parts[0]}:{hashlib.sha256(key.encode()).hexdigest()}"


def split(payload: dict) -> Iterator[tuple[str | None, str, str | None, str | None, dict]]:
    """(phone_number_id, event_type, dedupe_key, provider_event_id, payload) for each event."""
    for entry in _dicts(payload.get("entry")):
        for change in _dicts(entry.get("changes")):
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            metadata = value.get("metadata")
            number = metadata.get("phone_number_id") if isinstance(metadata, dict) else None
            if not isinstance(number, str) or len(number) > 64:
                number = None
            common = {k: v for k, v in value.items() if k not in ("messages", "statuses")}
            found = False
            for message in _dicts(value.get("messages")):
                if isinstance(message_id := message.get("id"), str):
                    found = True
                    yield number, "message", _key("msg", message_id), message_id, common | {"messages": [message]}
            for status in _dicts(value.get("statuses")):
                message_id, state = status.get("id"), status.get("status")
                if isinstance(message_id, str) and isinstance(state, str):
                    found = True
                    key = _key("status", message_id, state)
                    yield number, "status", key, message_id, common | {"statuses": [status]}
            if not found:
                yield number, str(change.get("field") or "unknown")[:60], None, None, value


def store(db: Session, payload: dict) -> None:
    """Persist every event once, commit, then queue the new ones."""
    accepted: list[tuple[uuid.UUID, uuid.UUID]] = []
    for number, event_type, key, provider_id, part in split(_clean(payload)):
        tenant_id = db.execute(text("select whatsapp_tenant(:n)"), {"n": number}).scalar() if number else None
        if tenant_id is not None:
            set_context(db, tenant_id=tenant_id)
        event_id = uuid.uuid4()
        wanted = event_type in ("message", "status")
        status = "unresolved" if tenant_id is None and number else "received" if wanted and tenant_id else "ignored"
        try:
            with db.begin_nested():
                db.add(
                    WebhookEvent(
                        id=event_id,
                        correlation_id=correlation_id()[:64] or None,
                        dedupe_key=key,
                        provider_event_id=provider_id[:200] if provider_id else None,
                        phone_number_id=number,
                        tenant_id=tenant_id,
                        event_type=event_type,
                        payload=part,
                        processing_status=status,
                    )
                )
        except IntegrityError as error:
            # Meta sends the same event again until it hears from us.
            if getattr(error.orig, "sqlstate", None) != "23505":
                raise
        else:
            if tenant_id is not None and status == "received":
                accepted.append((event_id, tenant_id))
    db.commit()
    for event_id, tenant_id in accepted:
        if not queue.publish("inbound.process_event", event_id, tenant_id):
            break  # waiting on a dead broker once per event would time Meta out; the sweeper takes the rest
