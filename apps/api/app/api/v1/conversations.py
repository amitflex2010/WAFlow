import uuid

from fastapi import APIRouter, Depends, Query

from app.api.deps import require
from app.core.context import TenantContext
from app.models.tables import Contact, Conversation
from app.schemas.conversations import ContactOut, ConversationOut, MessageOut
from app.services import history

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


def _out(conversation: Conversation, contact: Contact) -> ConversationOut:
    return ConversationOut(
        id=conversation.id,
        status=conversation.status,
        last_message_at=conversation.last_message_at,
        contact=ContactOut.model_validate(contact),
    )


@router.get("", response_model=list[ConversationOut])
def list_conversations(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    context: TenantContext = Depends(require("conversations.read")),
):
    return [_out(*row) for row in history.conversations(context, limit, offset)]


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
def list_messages(
    conversation_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    context: TenantContext = Depends(require("conversations.read")),
):
    return history.messages(context, conversation_id, limit, offset)


@router.post("/{conversation_id}/handoff", response_model=ConversationOut)
def hand_off(conversation_id: uuid.UUID, context: TenantContext = Depends(require("whatsapp.send"))):
    return _out(*history.set_status(context, conversation_id, "human_required"))


@router.post("/{conversation_id}/resume-ai", response_model=ConversationOut)
def resume_ai(conversation_id: uuid.UUID, context: TenantContext = Depends(require("whatsapp.send"))):
    return _out(*history.set_status(context, conversation_id, "open"))
