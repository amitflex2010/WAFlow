"""The super admin's views across businesses, read one tenant at a time under its row-level security."""

import logging
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import redis
from sqlalchemy import func, literal, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.context import TenantContext
from app.core.correlation import correlation_id
from app.core.db import set_context
from app.models.tables import (
    AgentRun,
    Conversation,
    Document,
    LlmUsage,
    Message,
    Payment,
    Tenant,
    WebhookEvent,
    WhatsAppAccount,
)
from app.schemas.operations import FailedJob, Health, TenantUsage, Usage
from app.services import billing, evaluation
from app.workers.celery_app import celery_app, redis_database

logger = logging.getLogger("app.operations")

QUEUES = ("inbound", "outbound", "ai", "documents", "celery")


def _tenants(db: Session) -> Iterator[Tenant]:
    """Each business in turn, with its context set."""
    for tenant in db.scalars(select(Tenant).order_by(Tenant.name, Tenant.id)).all():
        set_context(db, tenant_id=tenant.id)
        yield tenant


def _failures(tenant_id: uuid.UUID, since: datetime) -> dict:
    """What went wrong, per kind: (id, code, time). Codes only; never the thing that failed."""
    return {
        "webhook": select(WebhookEvent.id, WebhookEvent.error_code, WebhookEvent.received_at.label("at")).where(
            WebhookEvent.tenant_id == tenant_id,
            WebhookEvent.processing_status == "failed",
            WebhookEvent.received_at > since,
        ),
        "message": select(Message.id, Message.error_code, Message.updated_at.label("at")).where(
            Message.tenant_id == tenant_id,
            Message.direction == "outbound",
            Message.provider_status == "failed",
            Message.updated_at > since,
        ),
        "assistant": select(AgentRun.id, AgentRun.error_code, AgentRun.updated_at.label("at")).where(
            AgentRun.tenant_id == tenant_id, AgentRun.status == "failed", AgentRun.updated_at > since
        ),
        # A document's reason is a sentence we wrote; it names no file.
        "document": select(Document.id, Document.error_message, Document.updated_at.label("at")).where(
            Document.tenant_id == tenant_id, Document.processing_status == "failed", Document.updated_at > since
        ),
    }


def _count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


def _cost(db: Session, tenant_id: uuid.UUID, since: datetime) -> float | None:
    """The model bill for this business's calls on the shared key, test runs included. None: no prices set."""
    prices = (
        settings.llm_input_price_per_million,
        settings.llm_output_price_per_million,
        settings.embedding_price_per_million,
    )
    if not any(prices):
        return None
    total = 0.0
    query = (
        select(LlmUsage.kind, func.sum(LlmUsage.input_tokens), func.sum(LlmUsage.output_tokens))
        .where(LlmUsage.tenant_id == tenant_id, LlmUsage.key_source == "shared", LlmUsage.created_at > since)
        .group_by(LlmUsage.kind)
    )
    for kind, taken, given in db.execute(query).all():
        if kind == "embedding":
            total += taken * settings.embedding_price_per_million
        else:
            total += taken * settings.llm_input_price_per_million + given * settings.llm_output_price_per_million
    return round(total / 1_000_000, 4)


def usage(db: Session, days: int) -> Usage:
    since = datetime.now(UTC) - timedelta(days=days)
    out = []
    for tenant in _tenants(db):
        mine = tenant.id
        recent = (Message.tenant_id == mine, Message.created_at > since)
        documents = Document.tenant_id == mine
        tokens = {
            source: total
            for source, total in db.execute(
                select(LlmUsage.key_source, func.sum(LlmUsage.input_tokens + LlmUsage.output_tokens))
                .where(LlmUsage.tenant_id == mine, LlmUsage.created_at > since, LlmUsage.eval_run_id.is_(None))
                .group_by(LlmUsage.key_source)
            ).all()
        }
        context = TenantContext(db, mine, "system", None, correlation_id())
        standing = billing.standing(context)
        received = db.scalar(
            select(func.coalesce(func.sum(Payment.amount_minor_units), 0)).where(
                Payment.tenant_id == mine, Payment.status == "paid", Payment.paid_at > since
            )
        )
        out.append(
            TenantUsage(
                estimated_cost=_cost(db, mine, since),
                id=mine,
                name=tenant.name,
                status=tenant.status,
                whatsapp_status=db.scalar(
                    select(WhatsAppAccount.connection_status)
                    .where(WhatsAppAccount.tenant_id == mine, WhatsAppAccount.connection_status != "disconnected")
                    .limit(1)
                ),
                documents_ready=_count(db, Document, documents, Document.processing_status == "ready"),
                documents_failed=_count(db, Document, documents, Document.processing_status == "failed"),
                messages_in=_count(db, Message, *recent, Message.direction == "inbound"),
                messages_out=_count(db, Message, *recent, Message.direction == "outbound"),
                ai_replies=_count(db, Message, *recent, Message.source == "ai"),
                handoffs=_count(
                    db, AgentRun, AgentRun.tenant_id == mine, AgentRun.action == "handoff", AgentRun.created_at > since
                ),
                chats_waiting=_count(
                    db, Conversation, Conversation.tenant_id == mine, Conversation.status == "human_required"
                ),
                tokens_shared=tokens.get("shared", 0),
                tokens_own=tokens.get("tenant", 0),
                failures=sum(
                    _count(db, query.subquery())
                    for query in _failures(mine, since).values()  # type: ignore[arg-type]
                ),
                plan=standing.plan.name if standing.plan else None,
                plan_used=billing.used_in(context, standing.window_start),
                plan_limit=standing.limit,
                received_minor_units=int(received or 0),
                unanswered=_count(
                    db,
                    AgentRun,
                    AgentRun.tenant_id == mine,
                    AgentRun.knowledge == "not_found",
                    AgentRun.created_at > since,
                ),
                eval_tokens=evaluation.tokens_spent(context, since),
            )
        )
    money = sum(t.received_minor_units for t in out)
    currency = settings.cost_currency
    return Usage(days=days, received_minor_units=money, cost_currency=currency, tenants=out)


def failure_counts(db: Session, since: datetime) -> dict[str, int]:
    """How much went wrong since then, across all businesses, per kind."""
    counts: dict[str, int] = {}
    for tenant in _tenants(db):
        for kind, query in _failures(tenant.id, since).items():
            counts[kind] = counts.get(kind, 0) + _count(db, query.subquery())  # type: ignore[arg-type]
    return counts


def work_ages(db: Session) -> dict[str, int]:
    """Seconds the oldest unfinished piece of each kind has waited."""
    return {row.name: row.seconds for row in db.execute(text("select name, seconds from work_ages()"))}


def failed_jobs(db: Session, days: int, limit: int) -> list[FailedJob]:
    since = datetime.now(UTC) - timedelta(days=days)
    found: list[FailedJob] = []
    for tenant in _tenants(db):
        for kind, query in _failures(tenant.id, since).items():
            newest = query.add_columns(literal(kind)).order_by(text("at DESC")).limit(limit)
            found += [
                FailedJob(tenant_id=tenant.id, tenant_name=tenant.name, kind=kind, id=i, code=code or "unknown", at=at)
                for i, code, at, _ in db.execute(newest).all()
            ]
    return sorted(found, key=lambda job: job.at, reverse=True)[:limit]


def _no_counts() -> dict[str, dict[str, int]]:
    return {"events": {}, "outbound": {}, "runs": {}}


def queue_counts(db: Session) -> dict[str, dict[str, int]]:
    counts = _no_counts()
    for row in db.execute(text("select name, status, total from queue_metrics()")):
        counts.setdefault(row.name, {})[row.status] = row.total
    return counts


def queue_lengths() -> dict[str, int]:
    """Jobs waiting on the broker, per queue."""
    broker = redis.Redis.from_url(redis_database(settings.redis_url, 1), socket_connect_timeout=2, socket_timeout=2)
    with broker:
        return {name: broker.llen(name) for name in QUEUES}  # type: ignore[misc]


def count_workers() -> int:
    return len(celery_app.control.ping(timeout=1.0))


def health(db: Session) -> Health:
    """Each part is asked on its own, so one being down does not hide the others."""
    database, counts = True, _no_counts()
    ages: dict[str, int] = {}
    try:
        counts = queue_counts(db)
        ages = work_ages(db)
    except SQLAlchemyError:
        database = False
    broker, queues, workers = True, {}, 0
    try:
        queues = queue_lengths()
    except Exception as error:
        broker = False
        logger.warning("broker not answering (%s)", type(error).__name__)
    try:
        workers = count_workers()
    except Exception as error:
        logger.warning("workers not answering (%s)", type(error).__name__)
    return Health(database=database, queue_broker=broker, workers=workers, queues=queues, oldest_seconds=ages, **counts)
