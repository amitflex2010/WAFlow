import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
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
    must_change_password: Mapped[bool] = mapped_column(default=False)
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
    processed_at: Mapped[datetime | None]
    error_code: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime | None]
    correlation_id: Mapped[str | None]


class Contact(Base):
    __tablename__ = "contacts"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    phone_e164: Mapped[str | None]
    provider_user_id: Mapped[str | None]
    display_name: Mapped[str | None]
    consent_status: Mapped[str] = mapped_column(default="unknown")
    consent_source: Mapped[str | None]
    consent_updated_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    contact_id: Mapped[uuid.UUID]
    channel: Mapped[str] = mapped_column(default="whatsapp")
    status: Mapped[str] = mapped_column(default="open")
    assigned_user_id: Mapped[uuid.UUID | None]
    handoff_reason: Mapped[str | None]
    handoff_at: Mapped[datetime | None]
    unread_count: Mapped[int] = mapped_column(default=0)
    last_message_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID]
    whatsapp_account_id: Mapped[uuid.UUID | None]
    provider_message_id: Mapped[str | None]
    direction: Mapped[str]
    message_type: Mapped[str]
    text_body: Mapped[str | None]
    provider_status: Mapped[str | None]
    source: Mapped[str]
    detail: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime | None]
    error_code: Mapped[str | None]
    correlation_id: Mapped[str | None]
    created_at: Mapped[datetime] = set_by_database()
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class MessageDeliveryEvent(Base):
    __tablename__ = "message_delivery_events"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    provider_message_id: Mapped[str]
    message_id: Mapped[uuid.UUID | None]
    status: Mapped[str]
    provider_timestamp: Mapped[datetime | None]
    error_code: Mapped[str | None]


class Agent(Base):
    __tablename__ = "agents"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    name: Mapped[str]
    status: Mapped[str] = mapped_column(default="draft")
    default_model: Mapped[str | None]
    temperature: Mapped[float | None]
    active_version_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = set_by_database()
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class AgentPromptVersion(Base):
    __tablename__ = "agent_prompt_versions"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    agent_id: Mapped[uuid.UUID]
    version: Mapped[int]
    system_prompt: Mapped[str]
    policy_config: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = set_by_database()


class AgentRun(Base):
    __tablename__ = "agent_runs"
    knowledge: Mapped[str | None]
    unanswered_dismissed_at: Mapped[datetime | None]
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    agent_id: Mapped[uuid.UUID]
    prompt_version_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID]
    inbound_message_id: Mapped[uuid.UUID]
    reply_message_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(default="pending")
    action: Mapped[str | None]
    intent: Mapped[str | None]
    model: Mapped[str | None]
    error_code: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime | None]
    correlation_id: Mapped[str | None]
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = set_by_database()
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class LlmUsage(Base):
    __tablename__ = "llm_usage"
    eval_run_id: Mapped[uuid.UUID | None]
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    run_id: Mapped[uuid.UUID | None]
    attempt: Mapped[int] = mapped_column(default=1)
    agent_id: Mapped[uuid.UUID | None]
    prompt_version_id: Mapped[uuid.UUID | None]
    conversation_id: Mapped[uuid.UUID | None]
    provider: Mapped[str]
    model: Mapped[str]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    latency_ms: Mapped[int]
    error_code: Mapped[str | None]
    kind: Mapped[str] = mapped_column(default="chat")
    document_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = set_by_database()
    key_source: Mapped[str] = mapped_column(default="shared")


class TenantModelKey(Base):
    __tablename__ = "tenant_model_keys"
    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    secret_ref: Mapped[str]
    last4: Mapped[str]
    last_error: Mapped[str | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    filename: Mapped[str]
    object_key: Mapped[str]
    mime_type: Mapped[str]
    size_bytes: Mapped[int]
    sha256: Mapped[str]
    processing_status: Mapped[str] = mapped_column(default="processing")
    error_message: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    embedding_model: Mapped[str | None]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = set_by_database()
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())
    processed_at: Mapped[datetime | None]


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID]
    chunk_index: Mapped[int]
    content: Mapped[str]
    embedding: Mapped[list[float]] = mapped_column(Vector(1536))
    created_at: Mapped[datetime] = set_by_database()


class ConversationNote(Base):
    __tablename__ = "conversation_notes"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    conversation_id: Mapped[uuid.UUID]
    author_id: Mapped[uuid.UUID | None]
    body: Mapped[str]
    created_at: Mapped[datetime] = set_by_database()


class SubscriptionPlan(Base):
    __tablename__ = "subscription_plans"
    id: Mapped[uuid.UUID] = primary_id()
    code: Mapped[str]
    name: Mapped[str]
    price_minor_units: Mapped[int]
    currency: Mapped[str] = mapped_column(default="INR")
    entitlements: Mapped[dict] = mapped_column(JSONB, default=dict)
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = set_by_database()


class Subscription(Base):
    __tablename__ = "subscriptions"
    tenant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    plan_id: Mapped[uuid.UUID]
    status: Mapped[str]
    current_period_start: Mapped[datetime]
    current_period_end: Mapped[datetime]
    updated_at: Mapped[datetime] = mapped_column(server_default=FetchedValue(), onupdate=func.now())


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    plan_id: Mapped[uuid.UUID]
    receipt_number: Mapped[int] = mapped_column(server_default=FetchedValue())
    amount_minor_units: Mapped[int]
    currency: Mapped[str]
    months: Mapped[int]
    method: Mapped[str]
    reference: Mapped[str]
    status: Mapped[str] = mapped_column(default="paid")
    paid_at: Mapped[datetime] = set_by_database()
    refunded_at: Mapped[datetime | None]


class EvalCase(Base):
    __tablename__ = "eval_cases"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    question: Mapped[str]
    expected: Mapped[str]
    expected_document: Mapped[str | None]
    created_at: Mapped[datetime] = set_by_database()


class EvalRun(Base):
    __tablename__ = "eval_runs"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    agent_id: Mapped[uuid.UUID]
    prompt_version_id: Mapped[uuid.UUID]
    model: Mapped[str]
    top_k: Mapped[int]
    status: Mapped[str] = mapped_column(default="running")
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = set_by_database()
    finished_at: Mapped[datetime | None]


class EvalResult(Base):
    __tablename__ = "eval_results"
    id: Mapped[uuid.UUID] = primary_id()
    tenant_id: Mapped[uuid.UUID]
    run_id: Mapped[uuid.UUID]
    position: Mapped[int]
    question: Mapped[str]
    expected: Mapped[str]
    expected_document: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="pending")
    reply: Mapped[str | None]
    action: Mapped[str | None]
    intent: Mapped[str | None]
    knowledge: Mapped[str | None]
    excerpts: Mapped[list] = mapped_column(JSONB, default=list)
    verdict: Mapped[str | None]
    verdict_reason: Mapped[str | None]
    override: Mapped[str | None]
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    latency_ms: Mapped[int | None]
    error_code: Mapped[str | None]
