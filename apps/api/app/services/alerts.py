"""Tell the super admins when work piles up or keeps failing, once when it starts and once when it ends.

Runs in the worker, so it cannot report that the worker is gone: `/health/jobs` does that, to an outside monitor.
"""

import logging
import time
from datetime import UTC, datetime, timedelta

import redis
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.tables import PlatformAdmin, User
from app.services import email, operations

logger = logging.getLogger("app.alerts")

WAITING_SECONDS = 600
QUEUE_LENGTH = 100
FAILURES = 5
WINDOW = timedelta(minutes=15)
HEARTBEAT_KEY = "jobs:heartbeat"
ACTIVE_KEY = "alerts:active"
STALE_SECONDS = 180

_WAITING = {"events": "incoming WhatsApp events", "outbound": "outgoing messages", "runs": "assistant answers"}
_FAILING = {"webhook": "Receiving", "message": "Sending", "assistant": "The assistant", "document": "Documents"}


def _redis() -> redis.Redis:
    return redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)


queue_lengths = operations.queue_lengths


def beat() -> None:
    with _redis() as store:
        store.set(HEARTBEAT_KEY, int(time.time()))


def jobs_alive() -> bool:
    try:
        with _redis() as store:
            last = store.get(HEARTBEAT_KEY)
    except redis.RedisError:
        return False
    return last is not None and time.time() - int(last) < STALE_SECONDS  # type: ignore[arg-type]


def problems(db: Session) -> dict[str, str]:
    """What is wrong now: a key per problem and a sentence with counts only."""
    found: dict[str, str] = {}
    for row in db.execute(text("select name, seconds from work_ages()")).all():
        if row.seconds > WAITING_SECONDS:
            found[f"waiting:{row.name}"] = f"Work is waiting: {_WAITING[row.name]}, oldest {row.seconds // 60} minutes."
    for name, length in queue_lengths().items():
        if length > QUEUE_LENGTH:
            found[f"queue:{name}"] = f"Jobs are waiting in the {name} queue: {length}."
    since = datetime.now(UTC) - WINDOW
    for kind, count in operations.failure_counts(db, since).items():
        if count >= FAILURES:
            minutes = int(WINDOW.total_seconds() // 60)
            found[f"failing:{kind}"] = f"{_FAILING[kind]} failed {count} times in the last {minutes} minutes."
    return found


def _admins(db: Session) -> list[str]:
    query = select(User.email).join(PlatformAdmin, PlatformAdmin.user_id == User.id).where(User.status == "active")
    return list(db.scalars(query))


def check() -> None:
    with SessionLocal() as db:
        now = problems(db)
        recipients = _admins(db)
    with _redis() as store:
        before = {key.decode() for key in store.smembers(ACTIVE_KEY)}  # type: ignore[union-attr]
        started = [now[key] for key in now if key not in before]
        ended = sorted(before - now.keys())
        store.delete(ACTIVE_KEY)
        if now:
            store.sadd(ACTIVE_KEY, *now)
    link = f"\n\n{settings.app_url}/admin\n"
    for address in recipients:
        if started:
            email.send(address, "WAFlow: work is waiting or failing", "\n".join(started) + link)
        if ended:
            email.send(address, "WAFlow: a problem has cleared", "Cleared: " + ", ".join(ended) + link)
    if started:
        logger.warning("alerts raised: %s", ", ".join(sorted(now)))
