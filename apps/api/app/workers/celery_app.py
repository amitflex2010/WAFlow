from urllib.parse import urlsplit, urlunsplit

from celery import Celery

from app.core.config import settings


def redis_database(url: str, number: int) -> str:
    """The same Redis server as `url`, on another logical database."""
    return urlunsplit(urlsplit(url)._replace(path=f"/{number}"))


# Database 0 is the cache.
celery_app = Celery(
    "waflow",
    broker=redis_database(settings.redis_url, 1),
    backend=redis_database(settings.redis_url, 2),
    include=["app.workers.tasks"],
)
celery_app.conf.update(
    task_ignore_result=True,
    # A job is acknowledged when it is finished, so a worker that dies gives it back.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "sweep-unfinished-work": {"task": "system.sweep", "schedule": 30.0},
        "heartbeat": {"task": "system.heartbeat", "schedule": 60.0},
        "check-for-trouble": {"task": "system.check", "schedule": 300.0},
        "remove-old-content": {"task": "system.purge", "schedule": 86400.0},
    },
    task_routes={
        "inbound.*": {"queue": "inbound"},
        "outbound.*": {"queue": "outbound"},
        "agent.*": {"queue": "ai"},
        "documents.*": {"queue": "documents"},
    },
    # A request must not hang on a broker that is down.
    broker_connection_timeout=2,
    broker_transport_options={"visibility_timeout": 600, "socket_connect_timeout": 2, "socket_timeout": 10},
)


@celery_app.task(name="system.ping")
def ping() -> str:
    return "pong"
