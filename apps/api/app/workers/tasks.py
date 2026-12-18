"""Queued work. Arguments are ids only: Celery writes them to its logs."""

import uuid

from sqlalchemy import text

from app.core.db import SessionLocal
from app.services import inbound, outbound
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
        name = "inbound.process_event" if row.kind == "event" else "outbound.deliver"
        queue.publish(name, row.id, row.tenant_id)
