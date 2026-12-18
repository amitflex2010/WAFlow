import uuid
import zoneinfo
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, EmailStr, Field, StringConstraints


def _normalise_email(value):
    return value.strip().lower() if isinstance(value, str) else value


def _known_timezone(value: str) -> str:
    if value not in zoneinfo.available_timezones():
        raise ValueError("Unknown time zone.")
    return value


Email = Annotated[EmailStr, BeforeValidator(_normalise_email)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Password = Annotated[str, StringConstraints(min_length=10, max_length=128)]
Timezone = Annotated[str, AfterValidator(_known_timezone)]
Industry = Literal["salon", "healthcare", "gym", "real_estate", "education"]


class RegisterRequest(BaseModel):
    email: Email
    password: Password
    full_name: Name
    business_name: Name
    industry: Industry
    timezone: Timezone = "Asia/Kolkata"


class RegisterResponse(BaseModel):
    user_id: uuid.UUID
    tenant_id: uuid.UUID


class LoginRequest(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: Email


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    password: Password


class ActiveTenantRequest(BaseModel):
    tenant_id: uuid.UUID


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str


class MembershipOut(BaseModel):
    tenant_id: uuid.UUID
    name: str
    role: str
    status: str


class MeResponse(BaseModel):
    user: UserOut
    active_tenant_id: uuid.UUID | None
    memberships: list[MembershipOut]
    permissions: list[str]
    is_platform_admin: bool


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    # Needed only when the address has no account yet.
    full_name: Name | None = None
    password: Password | None = None
