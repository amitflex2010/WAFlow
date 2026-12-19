"""What the super admin sees across businesses: counts, codes and ids. No content."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class TenantUsage(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    whatsapp_status: str | None
    documents_ready: int
    documents_failed: int
    messages_in: int
    messages_out: int
    ai_replies: int
    handoffs: int
    chats_waiting: int
    tokens_shared: int
    tokens_own: int
    failures: int
    plan: str | None
    plan_used: int
    plan_limit: int | None
    received_minor_units: int
    unanswered: int
    eval_tokens: int
    estimated_cost: float | None


class Usage(BaseModel):
    days: int
    received_minor_units: int
    cost_currency: str
    tenants: list[TenantUsage]


class FailedJob(BaseModel):
    tenant_id: uuid.UUID
    tenant_name: str
    kind: Literal["webhook", "message", "assistant", "document"]
    id: uuid.UUID
    code: str
    at: datetime


class Health(BaseModel):
    database: bool
    queue_broker: bool
    workers: int
    queues: dict[str, int]
    events: dict[str, int]
    outbound: dict[str, int]
    runs: dict[str, int]
    oldest_seconds: dict[str, int]
