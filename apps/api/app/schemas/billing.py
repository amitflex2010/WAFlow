"""Plans, payments and what a business has used."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.auth import Name

Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z0-9-]{1,40}$")]
Paise = Annotated[int, Field(ge=0, le=1_000_000_000)]
Limit = Annotated[int, Field(ge=0, le=10_000_000)]


class NewPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    name: Name
    price_minor_units: Paise
    included_ai_conversations: Limit | None = None
    max_agents: Limit | None = None


class PlanPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    price_minor_units: Paise | None = None
    included_ai_conversations: Limit | None = None
    max_agents: Limit | None = None
    active: bool | None = None


class PlanOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    price_minor_units: int
    currency: str
    included_ai_conversations: int | None
    max_agents: int | None
    active: bool


class PaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_id: uuid.UUID
    months: Annotated[int, Field(ge=1, le=24)] = 1
    amount_minor_units: Paise
    method: Literal["upi", "bank", "cash", "other", "complimentary"]
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    receipt_number: int
    amount_minor_units: int
    currency: str
    months: int
    method: str
    reference: str
    status: str
    paid_at: datetime


class WhatsAppCounts(BaseModel):
    received: int
    sent: int
    templates: int


class TokenCounts(BaseModel):
    shared: int
    own: int


class Billing(BaseModel):
    status: Literal["none", "active", "expired", "cancelled"]
    plan: PlanOut | None
    period_end: datetime | None
    window_start: datetime
    window_end: datetime
    used: int
    limit: int | None
    warning: Literal["none", "near", "reached"]
    whatsapp: WhatsAppCounts
    tokens: TokenCounts
    payments: list[PaymentOut]
