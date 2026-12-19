"""Sending: record the message, then let a worker deliver it.

A message is marked `sending` before Meta is called. If we cannot know whether Meta got it, it is failed and left
for a person: a customer must never receive the same message twice because we guessed.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, text

from app.core.context import TenantContext, tenant_session
from app.core.correlation import correlation_id, set_correlation_id
from app.core.db import engine
from app.core.errors import ApiError
from app.integrations.meta_whatsapp.client import MetaError
from app.models.tables import AgentRun, Contact, Conversation, Message, Tenant, WhatsAppAccount
from app.services import audit, contacts, delivery, whatsapp
from app.workers import queue, retry

logger = logging.getLogger("app.outbound")

_UNSENT = ("queued", "sending")


def queue_message(
    context: TenantContext,
    account_id: uuid.UUID,
    to: str,
    text_body: str | None,
    template: tuple[str, str, list[str]] | None,
) -> Message:
    """Record one message and queue it. Commits."""
    account = whatsapp.get_account(context, account_id)
    if account.connection_status == "disconnected":
        raise ApiError(409, "whatsapp_disconnected", "This number is not connected.")
    if account.connection_status == "token_invalid":
        raise ApiError(409, "whatsapp_token_invalid", "Meta rejected the access token. Reconnect the number.")
    contact = contacts.resolve(context, to, None, None)
    if contact.consent_status == "opted_out":
        raise ApiError(409, "recipient_opted_out", "This person has opted out of messages.")
    conversation = contacts.open_conversation(context, contact)
    message = Message(
        id=uuid.uuid4(),
        tenant_id=context.tenant_id,
        conversation_id=conversation.id,
        whatsapp_account_id=account.id,
        direction="outbound",
        message_type="template" if template else "text",
        text_body=None if template else text_body,
        source="human",
        provider_status="queued",
        detail={"template": dict(zip(("name", "language", "parameters"), template, strict=True))} if template else {},
        correlation_id=correlation_id()[:64] or None,
    )
    context.db.add(message)
    # A person has stepped in: the assistant stays out until the conversation is handed back.
    answering = context.db.scalar(
        select(AgentRun.id)
        .where(
            AgentRun.tenant_id == context.tenant_id,
            AgentRun.conversation_id == conversation.id,
            AgentRun.status == "pending",
        )
        .limit(1)
    )
    if answering or conversation.status in ("ai_active", "human_required"):
        conversation.status = "human_active"
    conversation.last_message_at = datetime.now(UTC)
    audit.by(context, "whatsapp.message_queued", "message", message.id, type=message.message_type)
    context.db.commit()
    queue.publish("outbound.deliver", conversation.id, context.tenant_id)
    return message


def _next(context: TenantContext, conversation_id: uuid.UUID) -> Message | None:
    return context.db.scalar(
        select(Message)
        .where(
            Message.tenant_id == context.tenant_id,
            Message.conversation_id == conversation_id,
            Message.direction == "outbound",
            Message.provider_status.in_(_UNSENT),
        )
        .order_by(Message.created_at, Message.id)
        .limit(1)
    )


def _fail(context: TenantContext, message: Message, code: str) -> None:
    message.provider_status, message.error_code, message.next_attempt_at = "failed", code[:60], None
    context.db.commit()
    logger.warning("message %s failed (%s)", message.id, code)


def _blocker(context: TenantContext, message: Message, account: WhatsAppAccount | None) -> str | None:
    """Why this may not be sent, checked at the moment of sending."""
    tenant = context.db.get(Tenant, context.tenant_id)
    if tenant is None or tenant.status in ("suspended", "cancelled", "deleted"):
        return "tenant_suspended"
    opted_out = context.db.scalar(
        select(Contact.consent_status)
        .join(Conversation, Conversation.contact_id == Contact.id)
        .where(Conversation.id == message.conversation_id, Conversation.tenant_id == context.tenant_id)
    )
    if opted_out == "opted_out":
        return "recipient_opted_out"
    if account is None or account.connection_status == "disconnected":
        return "whatsapp_disconnected"
    if account.connection_status == "token_invalid":
        return "whatsapp_token_invalid"
    return None


def _send_one(context: TenantContext, message: Message) -> bool:
    """Try to send the oldest unsent message. False means: stop, it has to wait."""
    if message.provider_status == "sending":
        # Only the holder of the lock sends, so whoever set this is gone.
        _fail(context, message, "outcome_unknown")
        return True
    if message.next_attempt_at and message.next_attempt_at > datetime.now(UTC):
        return False
    account = context.db.get(WhatsAppAccount, message.whatsapp_account_id)
    if reason := _blocker(context, message, account):
        _fail(context, message, reason)
        return True
    assert account
    try:
        client = whatsapp.client_for(context, account)
    except ApiError as error:
        _fail(context, message, error.code)
        return True
    to = context.db.scalar(
        select(Contact.phone_e164)
        .join(Conversation, Conversation.contact_id == Contact.id)
        .where(Conversation.id == message.conversation_id, Conversation.tenant_id == context.tenant_id)
    )
    if not to:
        _fail(context, message, "no_recipient")
        return True
    message.provider_status, message.attempts = "sending", message.attempts + 1
    context.db.commit()

    try:
        if message.message_type == "template":
            template = message.detail["template"]
            provider_id = client.send_template(
                account.phone_number_id, to, template["name"], template["language"], template["parameters"]
            )
        else:
            provider_id = client.send_text(account.phone_number_id, to, message.text_body or "")
    except MetaError as error:
        if error.ambiguous:
            _fail(context, message, "outcome_unknown")
        elif error.retryable and message.attempts < retry.MAX_ATTEMPTS:
            wait = retry.backoff(message.attempts)
            message.provider_status, message.next_attempt_at = "queued", retry.after(wait)
            context.db.commit()
            queue.publish("outbound.deliver", message.conversation_id, context.tenant_id, countdown=wait)
            return False
        else:
            if error.kind == "token_invalid":
                whatsapp.mark_token_invalid(context, account, error.code)
            _fail(context, message, str(error.code) if error.code is not None else error.kind)
        return True

    delivery.lock_provider_id(context, provider_id)
    message.provider_message_id, message.provider_status = provider_id, "accepted"
    message.next_attempt_at = None
    context.db.flush()
    delivery.apply_stored(context, message)
    context.db.commit()
    return True


def deliver(tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    """Send what is waiting in one conversation, oldest first. Only one worker does this at a time."""
    key = {"k": f"send:{conversation_id}"}
    with engine.connect() as holder:
        # Tied to this connection, so it is released even if the process dies.
        if not holder.execute(text("select pg_try_advisory_lock(hashtextextended(:k, 0))"), key).scalar():
            return
        holder.commit()
        try:
            while True:
                with tenant_session(tenant_id, "worker") as context:
                    message = _next(context, conversation_id)
                    if message is None:
                        break
                    set_correlation_id(message.correlation_id or "")
                    if not _send_one(context, message):
                        break
        finally:
            holder.execute(text("select pg_advisory_unlock(hashtextextended(:k, 0))"), key)
            holder.commit()
    # A message queued while we were finishing found the lock taken.
    with tenant_session(tenant_id, "worker") as context:
        message = _next(context, conversation_id)
        waiting = message is not None and (not message.next_attempt_at or message.next_attempt_at <= datetime.now(UTC))
    if waiting:
        queue.publish("outbound.deliver", conversation_id, tenant_id)
