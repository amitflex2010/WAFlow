from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.schemas.auth import Email, Name, Password, Timezone
from app.schemas.tenant import TenantOut

MetaId = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{1,64}$")]
AccessToken = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\S{1,1000}$")]


class NewAdmin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: Name
    email: Email
    password: Password


class WhatsAppIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    waba_id: MetaId
    phone_number_id: MetaId
    access_token: AccessToken


class NewTenant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    timezone: Timezone = "Asia/Kolkata"
    admin: NewAdmin
    whatsapp: WhatsAppIn | None = None


class TemporaryPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: Password


class AdminOut(BaseModel):
    full_name: str
    email: str
    must_change_password: bool


class NumberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    waba_id: str
    phone_number_id: str
    display_phone_number: str
    connection_status: str


class TenantDetail(TenantOut):
    admin: AdminOut | None
    whatsapp: NumberOut | None


class CreatedTenant(TenantDetail):
    whatsapp_error: str | None
