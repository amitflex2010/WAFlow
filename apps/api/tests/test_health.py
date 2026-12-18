import redis
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api import health
from app.core.db import get_db
from app.main import app

client = TestClient(app)


def test_live():
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_when_database_and_redis_are_up():
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"database": True, "redis": True}


def test_ready_names_the_database_when_it_is_down():
    unreachable = create_engine("postgresql+psycopg://u:p@127.0.0.1:1/x", connect_args={"connect_timeout": 2})

    def broken_db():
        with Session(unreachable) as db:
            yield db

    app.dependency_overrides[get_db] = broken_db
    try:
        response = client.get("/health/ready")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {"database": False, "redis": True}


def test_ready_names_redis_when_it_is_down(monkeypatch):
    monkeypatch.setattr(health, "_redis", redis.Redis(port=1, socket_connect_timeout=1))

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"database": True, "redis": False}
