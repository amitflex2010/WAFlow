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
)


@celery_app.task(name="system.ping")
def ping() -> str:
    return "pong"
