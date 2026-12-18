"""Hand work to Celery. The database already holds it, so failing to publish loses nothing."""

import logging
import uuid

from app.workers.celery_app import celery_app

logger = logging.getLogger("app.queue")


def publish(name: str, *ids: uuid.UUID, countdown: float = 0) -> bool:
    """Call only after the work is committed. Ids are all that may be sent. False: the broker did not take it."""
    try:
        # ignore_result: otherwise the result backend subscribes first, and retries a dead Redis for a minute.
        celery_app.send_task(name, args=[str(i) for i in ids], countdown=countdown, retry=False, ignore_result=True)
    except Exception as error:
        logger.warning("could not queue %s (%s); the sweeper will", name, type(error).__name__)
        return False
    return True
