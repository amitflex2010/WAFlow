import uuid
from datetime import datetime

from pydantic import BaseModel


class DocumentOut(BaseModel):
    id: uuid.UUID
    filename: str
    size_bytes: int
    status: str
    error_message: str | None
    created_at: datetime
