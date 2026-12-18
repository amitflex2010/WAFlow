from celery import Celery

from app.core.config import settings

# The same Redis as the cache, on separate logical databases.
_redis_base = settings.redis_url.rsplit("/", 1)[0]

celery_app = Celery("waflow", broker=f"{_redis_base}/1", backend=f"{_redis_base}/2")


@celery_app.task(name="system.ping")
def ping() -> str:
    return "pong"
