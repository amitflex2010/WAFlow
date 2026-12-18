import uuid

from sqlalchemy import select

from app.core.context import TenantContext
from app.core.errors import ApiError
from app.models.tables import Contact, Conversation, Message


def conversations(context: TenantContext, limit: int, offset: int) -> list[tuple[Conversation, Contact]]:
    query = (
        select(Conversation, Contact)
        .join(Contact, Contact.id == Conversation.contact_id)
        .where(Conversation.tenant_id == context.tenant_id)
        .order_by(Conversation.last_message_at.desc().nulls_last(), Conversation.id)
    )
    return [(row[0], row[1]) for row in context.db.execute(query.limit(limit).offset(offset))]


def messages(context: TenantContext, conversation_id: uuid.UUID, limit: int, offset: int) -> list[Message]:
    found = context.db.scalar(
        select(Conversation.id).where(Conversation.tenant_id == context.tenant_id, Conversation.id == conversation_id)
    )
    if found is None:
        raise ApiError(404, "not_found", "No such conversation.")
    query = select(Message).where(Message.tenant_id == context.tenant_id, Message.conversation_id == conversation_id)
    return list(context.db.scalars(query.order_by(Message.created_at, Message.id).limit(limit).offset(offset)))
