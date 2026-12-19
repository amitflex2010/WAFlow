"""Turn a stored webhook event into contacts, conversations and messages.

Everything for one event happens in one transaction, so a worker that dies leaves nothing half done.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.context import TenantContext, tenant_session
from app.core.correlation import set_correlation_id
from app.models.tables import Conversation, Message, WebhookEvent, WhatsAppAccount
from app.services import audit, contacts, delivery
from app.services.agent import runtime
from app.workers import queue, retry

logger = logging.getLogger("app.inbound")

_OPT_OUT, _OPT_IN = ("stop", "unsubscribe"), ("start",)


class Unprocessable(Exception):
    """Trying again cannot help. The argument is a code, never data."""


def _locked_event(context: TenantContext, event_id: uuid.UUID) -> WebhookEvent | None:
    return context.db.scalar(
        select(WebhookEvent)
        .where(WebhookEvent.id == event_id, WebhookEvent.tenant_id == context.tenant_id)
        .with_for_update()
    )


def _time(value: object) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value), UTC)  # type: ignore[call-overload]
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _text_of(message: dict) -> tuple[str | None, dict]:
    kind = str(message.get("type"))
    detail = message.get(kind)
    detail = detail if isinstance(detail, dict) else {}
    if kind == "text":
        return detail.get("body"), {}
    if kind == "button":
        return detail.get("text"), detail
    if kind == "interactive":
        reply = detail.get("button_reply") or detail.get("list_reply") or {}
        return reply.get("title"), detail
    return detail.get("caption"), detail


def _profile_name(profiles: object, sender: object, user_id: str | None) -> str | None:
    """A delivery can carry several people: take the name only from the one who wrote."""
    for person in profiles if isinstance(profiles, list) else []:
        if (sender and person.get("wa_id") == sender) or (user_id and person.get("user_id") == user_id):
            name = (person.get("profile") or {}).get("name")
            return name if isinstance(name, str) else None
    return None


def _message(context: TenantContext, event: WebhookEvent) -> uuid.UUID | None:
    """Store the message. Returns the id of the assistant run it needs, if any."""
    message = event.payload["messages"][0]
    sender, user_id = message.get("from"), message.get("from_user_id")
    phone = f"+{sender.lstrip('+')}" if isinstance(sender, str) and sender.lstrip("+").isdigit() else None
    user_id = user_id[:128] if isinstance(user_id, str) and user_id else None
    if not phone and not user_id:
        raise Unprocessable("no_sender")
    name = _profile_name(event.payload.get("contacts"), sender, user_id)
    contact = contacts.resolve(context, phone[:20] if phone else None, user_id, name)
    conversation = contacts.open_conversation(context, contact)

    provider_id = message["id"][:200]
    if context.db.scalar(
        select(Message.id).where(Message.tenant_id == context.tenant_id, Message.provider_message_id == provider_id)
    ):
        return None
    at = _time(message.get("timestamp")) or event.received_at
    body, detail = _text_of(message)
    account = context.db.scalar(
        select(WhatsAppAccount.id)
        .where(WhatsAppAccount.tenant_id == context.tenant_id, WhatsAppAccount.phone_number_id == event.phone_number_id)
        .order_by(WhatsAppAccount.connection_status == "disconnected")
        .limit(1)
    )
    stored = Message(
        id=uuid.uuid4(),
        tenant_id=context.tenant_id,
        conversation_id=conversation.id,
        whatsapp_account_id=account,
        provider_message_id=provider_id,
        direction="inbound",
        message_type=str(message.get("type", "unknown"))[:30],
        text_body=body if isinstance(body, str) else None,
        source="customer",
        detail=detail,
        correlation_id=event.correlation_id,
        created_at=at,
    )
    context.db.add(stored)
    context.db.flush()
    if conversation.last_message_at is None or at > conversation.last_message_at:
        conversation.last_message_at = at
    conversation.unread_count = Conversation.unread_count + 1  # counted by the database

    word = body.strip().lower() if isinstance(body, str) else ""
    consent = "opted_out" if word in _OPT_OUT else "opted_in" if word in _OPT_IN else None
    if consent and (contact.consent_updated_at is None or at > contact.consent_updated_at):
        contact.consent_status, contact.consent_source, contact.consent_updated_at = consent, "whatsapp_keyword", at
        audit.by(context, f"contact.{consent}", "contact", contact.id)
    return runtime.create_run(context, conversation, contact, stored)


def _status(context: TenantContext, event: WebhookEvent) -> None:
    status = event.payload["statuses"][0]
    errors = status.get("errors") or [{}]
    code = errors[0].get("code") if isinstance(errors[0], dict) else None
    delivery.record(
        context,
        status["id"][:200],
        status["status"],
        _time(status.get("timestamp")),
        str(code)[:60] if code is not None else None,
    )


def process(tenant_id: uuid.UUID, event_id: uuid.UUID) -> None:
    """Apply one event once. A second run, at the same time or later, does nothing."""
    with tenant_session(tenant_id, "worker") as context:
        event = _locked_event(context, event_id)
        if event is None or event.processing_status != "received":
            return
        set_correlation_id(event.correlation_id or "")
        run_id = None
        if event.event_type == "message":
            run_id = _message(context, event)
        elif event.event_type == "status":
            _status(context, event)
        event.processing_status, event.processed_at, event.error_code = "processed", datetime.now(UTC), None
        context.db.commit()
    if run_id:
        queue.publish("agent.run", run_id, tenant_id)


def _record_failure(tenant_id: uuid.UUID, event_id: uuid.UUID, code: str, permanent: bool) -> None:
    with tenant_session(tenant_id, "worker") as context:
        event = _locked_event(context, event_id)
        if event is None or event.processing_status != "received":
            return
        event.attempts += 1
        event.error_code = code[:60]
        wait = None
        if permanent or event.attempts >= retry.MAX_ATTEMPTS:
            event.processing_status = "failed"
        else:
            wait = retry.backoff(event.attempts)
            event.next_attempt_at = retry.after(wait)
        context.db.commit()
    logger.warning("event %s failed (%s)", event_id, code)
    if wait is not None:
        queue.publish("inbound.process_event", event_id, tenant_id, countdown=wait)


def handle(tenant_id: uuid.UUID, event_id: uuid.UUID) -> None:
    """process(), with retries and a visible failure. Errors are reported by type: their text may hold data."""
    try:
        process(tenant_id, event_id)
    except Unprocessable as error:
        _record_failure(tenant_id, event_id, str(error), permanent=True)
    except Exception as error:
        _record_failure(tenant_id, event_id, type(error).__name__, permanent=False)
