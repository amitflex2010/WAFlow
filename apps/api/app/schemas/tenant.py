import json
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.auth import Email, Industry, Name, Timezone

Role = Literal["owner", "admin", "manager", "agent", "viewer"]
SettingKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.]{0,99}$")]


def _small(value: Any) -> Any:
    if len(json.dumps(value)) > 8192:
        raise ValueError("A setting may hold at most 8 KB.")
    return value


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    slug: str
    industry: str
    status: str
    timezone: str
    locale: str


class TenantUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    industry: Industry | None = None
    timezone: Timezone | None = None
    locale: Annotated[str, StringConstraints(pattern=r"^[a-z]{2}-[A-Z]{2}$")] | None = None


class SettingsIn(BaseModel):
    settings: dict[SettingKey, Annotated[Any, AfterValidator(_small)]] = Field(max_length=100)


class SettingsOut(BaseModel):
    settings: dict[str, Any]


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    status: str


class RoleChange(BaseModel):
    role: Role


class InvitationIn(BaseModel):
    email: Email
    role: Role


class InvitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    role: str
    expires_at: datetime


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    action: str
    actor_type: str
    actor_id: uuid.UUID | None
    resource_type: str | None
    resource_id: uuid.UUID | None
    correlation_id: str | None
    detail: dict
    created_at: datetime
