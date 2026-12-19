"""Queued work. Arguments are ids only: Celery writes them to its logs."""

import uuid

from sqlalchemy import text

from app.core.db import SessionLocal
from app.services import alerts, evaluation, inbound, ingestion, notifications, outbound, retention
from app.services.agent import runtime
from app.workers import queue
from app.workers.celery_app import celery_app


@celery_app.task(name="inbound.process_event")
def process_event(event_id: str, tenant_id: str) -> None:
    inbound.handle(uuid.UUID(tenant_id), uuid.UUID(event_id))


@celery_app.task(name="outbound.deliver")
def deliver(conversation_id: str, tenant_id: str) -> None:
    outbound.deliver(uuid.UUID(tenant_id), uuid.UUID(conversation_id))


@celery_app.task(name="system.sweep")
def sweep() -> None:
    """Queue again whatever was committed but never finished: the broker was down, or a worker died."""
    with SessionLocal() as db:
        rows = db.execute(text("select kind, id, tenant_id from pending_work(interval '60 seconds')")).all()
    for row in rows:
        name = {
            "event": "inbound.process_event",
            "conversation": "outbound.deliver",
            "run": "agent.run",
            "document": "documents.ingest",
        }[row.kind]
        queue.publish(name, row.id, row.tenant_id)


@celery_app.task(name="agent.run")
def agent_run(run_id: str, tenant_id: str) -> None:
    runtime.run(uuid.UUID(tenant_id), uuid.UUID(run_id))


# A damaged file must not hold a worker for ever.
@celery_app.task(name="documents.ingest", soft_time_limit=240, time_limit=300)
def ingest(document_id: str, tenant_id: str) -> None:
    ingestion.ingest(uuid.UUID(tenant_id), uuid.UUID(document_id))


@celery_app.task(name="notify.handoff")
def notify_handoff(conversation_id: str, tenant_id: str) -> None:
    notifications.handoff(uuid.UUID(tenant_id), uuid.UUID(conversation_id))


@celery_app.task(name="notify.usage")
def notify_usage(tenant_id: str) -> None:
    notifications.usage(uuid.UUID(tenant_id))


@celery_app.task(name="eval.case")
def eval_case(run_id: str, tenant_id: str) -> None:
    evaluation.run_case(uuid.UUID(tenant_id), uuid.UUID(run_id))


@celery_app.task(name="system.heartbeat")
def heartbeat() -> None:
    alerts.beat()


@celery_app.task(name="system.check")
def check_for_trouble() -> None:
    alerts.check()


@celery_app.task(name="system.purge")
def purge_old_content() -> None:
    retention.purge()
