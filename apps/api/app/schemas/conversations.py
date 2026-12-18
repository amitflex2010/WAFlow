import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    phone_e164: str | None
    display_name: str | None
    consent_status: str


class ConversationOut(BaseModel):
    id: uuid.UUID
    status: str
    last_message_at: datetime | None
    contact: ContactOut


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
