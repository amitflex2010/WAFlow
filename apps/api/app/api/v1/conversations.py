import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.api.deps import require
from app.core.context import TenantContext
from app.schemas.conversations import (
    AssignIn,
    ConversationDetail,
    ConversationOut,
    MessageOut,
    NoteIn,
    ReplyIn,
    StaffOut,
)
from app.services import inbox

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])

Status = Literal["open", "ai_active", "human_required", "human_active", "resolved"]


@router.get("", response_model=list[ConversationOut])
def list_conversations(
    status: Status | None = None,
    assigned: Literal["me", "none"] | None = None,
    q: str | None = Query(None, max_length=100),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    context: TenantContext = Depends(require("conversations.read")),
):
    return inbox.listing(context, status, assigned, q, limit, offset)


@router.get("/staff", response_model=list[StaffOut])
def list_staff(context: TenantContext = Depends(require("conversations.assign"))):
    return inbox.staff(context)


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: uuid.UUID,
    limit: int = Query(100, ge=1, le=500),
    context: TenantContext = Depends(require("conversations.read")),
):
    return inbox.detail(context, conversation_id, limit)


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
def list_messages(
    conversation_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    context: TenantContext = Depends(require("conversations.read")),
):
    return inbox.messages(context, conversation_id, limit, offset)


@router.post("/{conversation_id}/reply", response_model=ConversationOut)
def reply(conversation_id: uuid.UUID, body: ReplyIn, context: TenantContext = Depends(require("whatsapp.send"))):
    return inbox.reply(context, conversation_id, body.text)


@router.post("/{conversation_id}/assign", response_model=ConversationOut)
def assign(conversation_id: uuid.UUID, body: AssignIn, context: TenantContext = Depends(require("whatsapp.send"))):
    return inbox.assign(context, conversation_id, body.user_id)


@router.post("/{conversation_id}/handoff", response_model=ConversationOut)
def hand_off(conversation_id: uuid.UUID, context: TenantContext = Depends(require("whatsapp.send"))):
    return inbox.hand_off(context, conversation_id)


@router.post("/{conversation_id}/resume-ai", response_model=ConversationOut)
def resume_ai(conversation_id: uuid.UUID, context: TenantContext = Depends(require("whatsapp.send"))):
    return inbox.resume_ai(context, conversation_id)


@router.post("/{conversation_id}/resolve", response_model=ConversationOut)
def resolve(conversation_id: uuid.UUID, context: TenantContext = Depends(require("whatsapp.send"))):
    return inbox.resolve(context, conversation_id)


@router.post("/{conversation_id}/read", status_code=204)
def mark_read(conversation_id: uuid.UUID, context: TenantContext = Depends(require("whatsapp.send"))):
    inbox.mark_read(context, conversation_id)


@router.post("/{conversation_id}/notes", status_code=201)
def add_note(conversation_id: uuid.UUID, body: NoteIn, context: TenantContext = Depends(require("whatsapp.send"))):
    inbox.add_note(context, conversation_id, body.body)
