from app.core.config import settings
from app.workers.celery_app import celery_app, ping


def test_ping_returns_pong():
    assert ping() == "pong"
    assert "system.ping" in celery_app.tasks


def test_broker_and_results_use_their_own_redis_databases():
    base = settings.redis_url.rsplit("/", 1)[0]

    assert celery_app.conf.broker_url == f"{base}/1"
    assert celery_app.conf.result_backend == f"{base}/2"
