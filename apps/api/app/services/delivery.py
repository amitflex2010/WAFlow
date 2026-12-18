"""What became of messages we sent. Statuses arrive in any order, sometimes before we know the message."""

from datetime import datetime

from sqlalchemy import select

from app.core.context import TenantContext
from app.models.tables import Message, MessageDeliveryEvent
from app.services import contacts

_RANK = {"queued": 0, "sending": 0, "accepted": 0, "sent": 1, "delivered": 2, "read": 3}


def lock_provider_id(context: TenantContext, provider_message_id: str) -> None:
    contacts.lock(context, f"wamid:{provider_message_id}")


def apply(message: Message, status: str, error_code: str | None) -> None:
    current = message.provider_status or "queued"
    if status == "failed":
        if current not in ("delivered", "read"):
            message.provider_status, message.error_code = "failed", error_code
    elif current == "failed":
        # Proof of arrival outranks a failure report.
        if status in ("delivered", "read"):
            message.provider_status, message.error_code = status, None
    elif _RANK[status] > _RANK[current]:
        message.provider_status = status


def record(
    context: TenantContext, provider_message_id: str, status: str, at: datetime | None, error_code: str | None
) -> None:
    """Keep the report and apply it if the message is known. The caller commits."""
    status = "read" if status == "played" else status
    if status not in ("sent", "delivered", "read", "failed"):
        return
    lock_provider_id(context, provider_message_id)
    message = context.db.scalar(
        select(Message).where(
            Message.tenant_id == context.tenant_id, Message.provider_message_id == provider_message_id
        )
    )
    seen = context.db.scalar(
        select(MessageDeliveryEvent.id).where(
            MessageDeliveryEvent.tenant_id == context.tenant_id,
            MessageDeliveryEvent.provider_message_id == provider_message_id,
            MessageDeliveryEvent.status == status,
        )
    )
    if seen is None:
        context.db.add(
            MessageDeliveryEvent(
                tenant_id=context.tenant_id,
                provider_message_id=provider_message_id,
                message_id=message.id if message else None,
                status=status,
                provider_timestamp=at,
                error_code=error_code,
            )
        )
    if message is not None:
        apply(message, status, error_code)
    context.db.flush()


def apply_stored(context: TenantContext, message: Message) -> None:
    """Apply reports that arrived before the message had Meta's id. The caller commits."""
    assert message.provider_message_id
    lock_provider_id(context, message.provider_message_id)
    events = context.db.scalars(
        select(MessageDeliveryEvent).where(
            MessageDeliveryEvent.tenant_id == context.tenant_id,
            MessageDeliveryEvent.provider_message_id == message.provider_message_id,
        )
    )
    for event in events:
        event.message_id = message.id
        apply(message, event.status, event.error_code)
