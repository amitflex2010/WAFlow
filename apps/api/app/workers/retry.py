import random
from datetime import UTC, datetime, timedelta

MAX_ATTEMPTS = 5


def backoff(attempts: int) -> float:
    """Seconds to wait after the nth failure, spread so that many failures do not return together."""
    return min(300, 5 * 2**attempts) * random.uniform(0.8, 1.2)


def after(seconds: float) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=seconds)
