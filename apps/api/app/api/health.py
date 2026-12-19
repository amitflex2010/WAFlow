import redis
from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.services import alerts

router = APIRouter(prefix="/health", tags=["health"])
_redis = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)


def _database_up(db: Session) -> bool:
    try:
        db.execute(text("select 1"))
    except SQLAlchemyError:
        return False
    return True


def _redis_up() -> bool:
    try:
        return bool(_redis.ping())
    except redis.RedisError:
        return False


@router.get("/live")
def live():
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response, db: Session = Depends(get_db)):
    checks = {"database": _database_up(db), "redis": _redis_up()}
    if not all(checks.values()):
        response.status_code = 503
    return checks


@router.get("/jobs")
def jobs(response: Response):
    """For an outside monitor: is the background worker still running its schedule?"""
    if alerts.jobs_alive():
        return {"status": "ok"}
    response.status_code = 503
    return {"status": "stalled"}
