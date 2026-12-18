"""Failed sign-in counters, kept in Redis. If Redis is down they stand aside."""

import logging

import redis

from app.core.config import settings
from app.core.security import digest

logger = logging.getLogger("waflow.throttle")
WINDOW_SECONDS = 15 * 60
_redis = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1)


def _key(scope: str, who: str) -> str:
    # Only a hash of the address is stored.
    return f"throttle:{scope}:{digest(who.lower())[:32]}"


def blocked(scope: str, who: str, limit: int) -> bool:
    try:
        return int(_redis.get(_key(scope, who)) or 0) >= limit  # type: ignore[arg-type]
    except redis.RedisError:
        logger.warning("throttle unavailable; not limiting")
        return False


def record_failure(scope: str, who: str) -> None:
    try:
        key = _key(scope, who)
        if _redis.incr(key) == 1:
            _redis.expire(key, WINDOW_SECONDS)
    except redis.RedisError:
        logger.warning("throttle unavailable; failure not counted")


def clear(scope: str, who: str) -> None:
    try:
        _redis.delete(_key(scope, who))
    except redis.RedisError:
        logger.warning("throttle unavailable; counter not cleared")
