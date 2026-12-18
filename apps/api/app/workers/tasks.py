"""Queued work. Arguments are ids only: Celery writes them to its logs."""

import uuid

from app.services import inbound, outbound
from app.workers.celery_app import celery_app


@celery_app.task(name="inbound.process_event")
def process_event(event_id: str, tenant_id: str) -> None:
    inbound.handle(uuid.UUID(tenant_id), uuid.UUID(event_id))


@celery_app.task(name="outbound.deliver")
def deliver(conversation_id: str, tenant_id: str) -> None:
    outbound.deliver(uuid.UUID(tenant_id), uuid.UUID(conversation_id))
