import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, FetchedValue, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


def primary_id() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def set_by_database() -> Mapped[datetime]:
    return mapped_column(server_default=FetchedValue())


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = primary_id()
    name: Mapped[str]
    slug: Mapped[str]
    industry: Mapped[str]
    status: Mapped[str] = mapped_column(default="active")
    timezone: Mapped[str] = mapped_column(default="Asia/Kolkata")
    locale: Mapped[str] = mapped_column(default="en-IN")
    created_at: Mapped[datetime] = set_by_database()
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = primary_id()
    email: Mapped[str]
    password_hash: Mapped[str]
    full_name: Mapped[str]
    status: Mapped[str] = mapped_column(default="active")
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class TenantUser(Base):
    __tablename__ = "tenant_users"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    role: Mapped[str]
    status: Mapped[str] = mapped_column(default="active")
    created_at: Mapped[datetime] = set_by_database()


class TenantSetting(Base):
    __tablename__ = "tenant_settings"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    setting_key: Mapped[str]
    setting_value: Mapped[Any] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class PlatformAdmin(Base):
    __tablename__ = "platform_admins"
    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[uuid.UUID] = primary_id()
    user_id: Mapped[uuid.UUID]
    active_tenant_id: Mapped[uuid.UUID | None]
    access_hash: Mapped[str]
    access_expires_at: Mapped[datetime]
    refresh_hash: Mapped[str]
    previous_refresh_hash: Mapped[str | None]
    rotated_at: Mapped[datetime | None]
    refresh_expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class EmailToken(Base):
    __tablename__ = "email_tokens"
    id: Mapped[uuid.UUID] = primary_id()
    token_hash: Mapped[str]
    purpose: Mapped[str]
    email: Mapped[str]
    user_id: Mapped[uuid.UUID | None]
    tenant_id: Mapped[uuid.UUID | None]
    role: Mapped[str | None]
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = set_by_database()


class AuditLog(Base):
    __tablename__ = "audit_logs"
    # A row with no tenant cannot be read back, so the insert must not ask for it.
    __mapper_args__ = {"eager_defaults": False}
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID | None]
    actor_type: Mapped[str]
    actor_id: Mapped[uuid.UUID | None]
    action: Mapped[str]
    resource_type: Mapped[str | None]
    resource_id: Mapped[uuid.UUID | None]
    correlation_id: Mapped[str | None]
    detail: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = set_by_database()


class Secret(Base):
    __tablename__ = "secrets"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    ciphertext: Mapped[str]


class WhatsAppAccount(Base):
    __tablename__ = "whatsapp_accounts"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    waba_id: Mapped[str]
    phone_number_id: Mapped[str]
    display_phone_number: Mapped[str]
    business_name: Mapped[str]
    access_token_secret_ref: Mapped[str | None]
    connection_status: Mapped[str]
    quality_status: Mapped[str | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    # A row with no tenant cannot be read back, so the insert must not ask for it.
    __mapper_args__ = {"eager_defaults": False}
    id: Mapped[uuid.UUID] = primary_id()
    dedupe_key: Mapped[str | None]
    provider_event_id: Mapped[str | None]
    phone_number_id: Mapped[str | None]
    tenant_id: Mapped[uuid.UUID | None]
    event_type: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSONB)
    processing_status: Mapped[str]
    received_at: Mapped[datetime] = set_by_database()
