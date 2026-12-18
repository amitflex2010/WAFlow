import pytest

from app.core.config import settings
from app.workers.celery_app import celery_app, ping, redis_database


def test_ping_returns_pong():
    assert ping() == "pong"
    assert "system.ping" in celery_app.tasks


def test_broker_and_results_use_their_own_redis_databases():
    base = settings.redis_url.rsplit("/", 1)[0]

    assert celery_app.conf.broker_url == f"{base}/1"
    assert celery_app.conf.result_backend == f"{base}/2"


@pytest.mark.parametrize("url", ["redis://cache:6379", "redis://cache:6379/", "redis://cache:6379/0"])
def test_redis_database_is_chosen_whether_or_not_the_url_names_one(url):
    assert redis_database(url, 1) == "redis://cache:6379/1"
