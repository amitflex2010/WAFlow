import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    phone_e164: str | None
    display_name: str | None
    consent_status: str


class StaffOut(BaseModel):
    id: uuid.UUID
    name: str


class ConversationOut(BaseModel):
    id: uuid.UUID
    status: str
    last_message_at: datetime | None
    contact: ContactOut
    assignee: StaffOut | None
    unread: int
    handoff_reason: str | None
    last_text: str | None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    direction: str
    source: str
    message_type: str
    text_body: str | None
    provider_status: str | None
    error_code: str | None
    created_at: datetime
    sent_by: str | None = None


class NoteOut(BaseModel):
    id: uuid.UUID
    body: str
    author: str | None
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    total_messages: int
    notes: list[NoteOut]
    reply_blocked: str | None  # why nobody can write to the customer now


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class AssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: uuid.UUID | None
