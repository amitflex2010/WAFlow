import time
import uuid

from celery import Celery

from app.workers import queue
from app.workers.celery_app import celery_app
from app.workers.queue import publish  # the real one: other tests replace the module attribute

NOWHERE = "redis://nowhere.invalid:6379/1"


def test_publishing_to_a_dead_broker_gives_up_quickly(monkeypatch):
    dead = Celery("dead", broker=NOWHERE, backend=NOWHERE)
    dead.conf.update(
        task_ignore_result=True,
        broker_connection_timeout=celery_app.conf.broker_connection_timeout,
        broker_transport_options=celery_app.conf.broker_transport_options,
    )
    monkeypatch.setattr(queue, "celery_app", dead)
    started = time.monotonic()

    publish("inbound.process_event", uuid.uuid4())

    assert time.monotonic() - started < 5
