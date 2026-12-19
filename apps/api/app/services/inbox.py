"""What staff see and do with conversations.

Every change locks the conversation row, so two people, or a person and the assistant, cannot both act on the
state they read. A person who holds a conversation keeps it until someone allowed to move it does.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import aliased

from app.core.context import TenantContext
from app.core.correlation import correlation_id
from app.core.errors import ApiError
from app.core.permissions import ROLES
from app.models.tables import (
    Contact,
    Conversation,
    ConversationNote,
    Message,
    TenantUser,
    User,
    WhatsAppAccount,
)
from app.schemas.conversations import (
    ContactOut,
    ConversationDetail,
    ConversationOut,
    MessageOut,
    NoteOut,
    StaffOut,
)
from app.services import audit
from app.workers import queue

# WhatsApp allows free text only this long after the customer last wrote.
WINDOW = timedelta(hours=24)
FINISHED = ("resolved", "closed")
REPLIERS = tuple(role for role, allowed in ROLES.items() if "whatsapp.send" in allowed)

_REFUSALS = {
    "conversation_closed": "This conversation is finished.",
    "no_recipient": "There is no phone number to reply to.",
    "recipient_opted_out": "This person has opted out of messages.",
    "window_closed": "WhatsApp allows a reply only within 24 hours of the customer's last message.",
    "whatsapp_disconnected": "This number is not connected.",
    "whatsapp_token_invalid": "Meta rejected the access token. Reconnect the number.",
}


def _staff_query(context: TenantContext):
    return (
        select(User.id, User.full_name)
        .join(TenantUser, TenantUser.user_id == User.id)
        .where(
            TenantUser.tenant_id == context.tenant_id,
            TenantUser.status == "active",
            TenantUser.role.in_(REPLIERS),
        )
    )


def staff(context: TenantContext) -> list[StaffOut]:
    found = context.db.execute(_staff_query(context).order_by(User.full_name, User.id))
    return [StaffOut(id=row.id, name=row.full_name) for row in found]


def _staff_member(context: TenantContext, user_id: uuid.UUID | None) -> StaffOut | None:
    if user_id is None:
        return None
    row = context.db.execute(_staff_query(context).where(User.id == user_id)).first()
    return StaffOut(id=row.id, name=row.full_name) if row else None


def _query(context: TenantContext):
    """Conversation, contact, the assignee if they are still staff, and the latest text."""
    member = aliased(TenantUser)
    last_text = (
        select(Message.text_body)
        .where(Message.tenant_id == context.tenant_id, Message.conversation_id == Conversation.id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
        .correlate(Conversation)
        .scalar_subquery()
    )
    query = (
        select(Conversation, Contact, User.id.label("staff_id"), User.full_name, last_text.label("last_text"))
        .join(Contact, Contact.id == Conversation.contact_id)
        .outerjoin(
            member,
            and_(
                member.tenant_id == Conversation.tenant_id,
                member.user_id == Conversation.assigned_user_id,
                member.status == "active",
                member.role.in_(REPLIERS),
            ),
        )
        .outerjoin(User, User.id == member.user_id)
        .where(Conversation.tenant_id == context.tenant_id)
    )
    return query


def _fields(row) -> dict:
    conversation, contact = row[0], row[1]
    return {
        "id": conversation.id,
        "status": conversation.status,
        "last_message_at": conversation.last_message_at,
        "contact": ContactOut.model_validate(contact),
        "assignee": StaffOut(id=row.staff_id, name=row.full_name) if row.staff_id else None,
        "unread": conversation.unread_count,
        "handoff_reason": conversation.handoff_reason,
        "last_text": row.last_text[:200] if row.last_text else None,
    }


def listing(
    context: TenantContext, status: str | None, assigned: str | None, q: str | None, limit: int, offset: int
) -> list[ConversationOut]:
    query = _query(context)
    if status:
        query = query.where(Conversation.status == status)
    if assigned == "me":
        query = query.where(User.id == context.actor_id)
    elif assigned == "none":
        query = query.where(User.id.is_(None), Conversation.status.not_in(FINISHED))
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        query = query.where(
            or_(Contact.display_name.ilike(pattern, escape="\\"), Contact.phone_e164.like(pattern, escape="\\"))
        )
    query = query.order_by(Conversation.last_message_at.desc().nulls_last(), Conversation.id)
    return [ConversationOut(**_fields(row)) for row in context.db.execute(query.limit(limit).offset(offset))]


def one(context: TenantContext, conversation_id: uuid.UUID) -> ConversationOut:
    row = context.db.execute(_query(context).where(Conversation.id == conversation_id)).first()
    if row is None:
        raise ApiError(404, "not_found", "No such conversation.")
    return ConversationOut(**_fields(row))


def messages(context: TenantContext, conversation_id: uuid.UUID, limit: int, offset: int) -> list[Message]:
    one(context, conversation_id)
    query = select(Message).where(Message.tenant_id == context.tenant_id, Message.conversation_id == conversation_id)
    return list(context.db.scalars(query.order_by(Message.created_at, Message.id).limit(limit).offset(offset)))


def _inbound_account(context: TenantContext, conversation_id: uuid.UUID) -> tuple[Message | None, str | None]:
    """The customer's last message, and why the number it came in on cannot send."""
    last = context.db.scalar(
        select(Message)
        .where(
            Message.tenant_id == context.tenant_id,
            Message.conversation_id == conversation_id,
            Message.direction == "inbound",
        )
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    account = context.db.get(WhatsAppAccount, last.whatsapp_account_id) if last and last.whatsapp_account_id else None
    if account is None or account.connection_status == "disconnected":
        return last, "whatsapp_disconnected"
    if account.connection_status == "token_invalid":
        return last, "whatsapp_token_invalid"
    return last, None


def _blocked(context: TenantContext, conversation_id: uuid.UUID, status: str) -> tuple[str | None, uuid.UUID | None]:
    """(why nobody can write to the customer, the number to send from)."""
    if status in FINISHED:
        return "conversation_closed", None
    contact = context.db.scalar(
        select(Contact)
        .join(Conversation, Conversation.contact_id == Contact.id)
        .where(Conversation.tenant_id == context.tenant_id, Conversation.id == conversation_id)
    )
    assert contact
    if not contact.phone_e164:
        return "no_recipient", None
    if contact.consent_status == "opted_out":
        return "recipient_opted_out", None
    last, account_problem = _inbound_account(context, conversation_id)
    if last is None or datetime.now(UTC) - last.created_at > WINDOW:
        return "window_closed", None
    return account_problem, last.whatsapp_account_id


def detail(context: TenantContext, conversation_id: uuid.UUID, limit: int) -> ConversationDetail:
    base = one(context, conversation_id)
    mine = (Message.tenant_id == context.tenant_id, Message.conversation_id == conversation_id)
    total = context.db.scalar(select(func.count()).select_from(Message).where(*mine)) or 0
    newest = context.db.scalars(
        select(Message).where(*mine).order_by(Message.created_at.desc(), Message.id.desc()).limit(limit)
    ).all()
    notes = context.db.execute(
        select(ConversationNote, User.full_name)
        .outerjoin(User, User.id == ConversationNote.author_id)
        .where(ConversationNote.tenant_id == context.tenant_id, ConversationNote.conversation_id == conversation_id)
        .order_by(ConversationNote.created_at, ConversationNote.id)
    ).all()
    senders = {m.detail.get("sent_by") for m in newest if m.detail.get("sent_by")}
    names = {
        str(row.id): row.full_name
        for row in context.db.execute(select(User.id, User.full_name).where(User.id.in_(senders)))
    }
    thread = []
    for message in reversed(newest):
        out = MessageOut.model_validate(message)
        out.sent_by = names.get(message.detail.get("sent_by", ""))
        thread.append(out)
    return ConversationDetail(
        **base.model_dump(),
        messages=thread,
        total_messages=total,
        notes=[NoteOut(id=n.id, body=n.body, author=author, created_at=n.created_at) for n, author in notes],
        reply_blocked=_blocked(context, conversation_id, base.status)[0],
    )


def _locked(context: TenantContext, conversation_id: uuid.UUID, open_only: bool = True) -> Conversation:
    conversation = context.db.scalar(
        select(Conversation)
        .where(Conversation.tenant_id == context.tenant_id, Conversation.id == conversation_id)
        .with_for_update(key_share=True)
    )
    if conversation is None:
        raise ApiError(404, "not_found", "No such conversation.")
    if open_only and conversation.status in FINISHED:
        raise ApiError(409, "conversation_closed", _REFUSALS["conversation_closed"])
    return conversation


def _taken(holder: StaffOut) -> ApiError:
    return ApiError(409, "assigned_to_another", f"{holder.name} is handling this conversation.")


def _check_holder(context: TenantContext, conversation: Conversation) -> None:
    """Someone else's conversation may be moved only by those who assign work."""
    holder = _staff_member(context, conversation.assigned_user_id)
    if holder and holder.id != context.actor_id and "conversations.assign" not in context.permissions:
        raise _taken(holder)


def reply(context: TenantContext, conversation_id: uuid.UUID, body: str) -> ConversationOut:
    """Queue a staff member's message and hand them the conversation. Commits."""
    conversation = _locked(context, conversation_id)
    holder = _staff_member(context, conversation.assigned_user_id)
    if holder and holder.id != context.actor_id:
        raise _taken(holder)
    blocked, account_id = _blocked(context, conversation_id, conversation.status)
    if blocked:
        raise ApiError(409, blocked, _REFUSALS[blocked])
    message = Message(
        id=uuid.uuid4(),
        tenant_id=context.tenant_id,
        conversation_id=conversation.id,
        whatsapp_account_id=account_id,
        direction="outbound",
        message_type="text",
        text_body=body,
        source="human",
        provider_status="queued",
        detail={"sent_by": str(context.actor_id)},
        correlation_id=correlation_id()[:64] or None,
    )
    context.db.add(message)
    conversation.status, conversation.assigned_user_id = "human_active", context.actor_id
    conversation.unread_count, conversation.last_message_at = 0, datetime.now(UTC)
    audit.by(context, "conversation.reply", "conversation", conversation.id, message_id=str(message.id))
    context.db.commit()
    queue.publish("outbound.deliver", conversation_id, context.tenant_id)
    return one(context, conversation_id)


def assign(context: TenantContext, conversation_id: uuid.UUID, user_id: uuid.UUID | None) -> ConversationOut:
    """Give a conversation to someone, or put it back in the queue. Commits."""
    conversation = _locked(context, conversation_id)
    _check_holder(context, conversation)
    if user_id is not None:
        if user_id != context.actor_id and "conversations.assign" not in context.permissions:
            raise ApiError(403, "forbidden", "Your role does not allow assigning other people.")
        if _staff_member(context, user_id) is None:
            raise ApiError(422, "not_staff", "Choose someone on your team who can reply.")
        conversation.status = "human_active"
    elif conversation.status == "human_active":
        conversation.status, conversation.handoff_at = "human_required", datetime.now(UTC)
    conversation.assigned_user_id = user_id
    audit.by(
        context,
        "conversation.assigned",
        "conversation",
        conversation.id,
        assignee=str(user_id) if user_id else None,
    )
    context.db.commit()
    return one(context, conversation_id)


def hand_off(context: TenantContext, conversation_id: uuid.UUID) -> ConversationOut:
    """Take a conversation from the assistant and leave it waiting for a person. Commits."""
    conversation = _locked(context, conversation_id)
    _check_holder(context, conversation)
    conversation.status, conversation.assigned_user_id = "human_required", None
    conversation.handoff_reason, conversation.handoff_at = "staff", datetime.now(UTC)
    audit.by(context, "conversation.human_required", "conversation", conversation.id)
    context.db.commit()
    return one(context, conversation_id)


def resume_ai(context: TenantContext, conversation_id: uuid.UUID) -> ConversationOut:
    conversation = _locked(context, conversation_id)
    _check_holder(context, conversation)
    conversation.status, conversation.assigned_user_id = "open", None
    conversation.handoff_reason, conversation.handoff_at = None, None
    audit.by(context, "conversation.open", "conversation", conversation.id)
    context.db.commit()
    return one(context, conversation_id)


def resolve(context: TenantContext, conversation_id: uuid.UUID) -> ConversationOut:
    conversation = _locked(context, conversation_id)
    _check_holder(context, conversation)
    conversation.status, conversation.unread_count = "resolved", 0
    audit.by(context, "conversation.resolved", "conversation", conversation.id)
    context.db.commit()
    return one(context, conversation_id)


def mark_read(context: TenantContext, conversation_id: uuid.UUID) -> None:
    _locked(context, conversation_id, open_only=False).unread_count = 0
    context.db.commit()


def add_note(context: TenantContext, conversation_id: uuid.UUID, body: str) -> None:
    conversation = _locked(context, conversation_id, open_only=False)
    context.db.add(
        ConversationNote(
            tenant_id=context.tenant_id, conversation_id=conversation.id, author_id=context.actor_id, body=body
        )
    )
    audit.by(context, "conversation.note_added", "conversation", conversation.id)
    context.db.commit()
