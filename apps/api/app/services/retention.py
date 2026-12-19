"""Customer content is not kept for ever: raw events lose it after a month, messages go after a year."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.core.config import settings
from app.core.db import SessionLocal

logger = logging.getLogger("app.retention")

BATCH = 2000
ROUNDS = 500  # enough for a large backlog; the next day continues


def purge() -> int:
    """Remove what is past its time, a batch per transaction. Returns how many rows changed."""
    now = datetime.now(UTC)
    cutoffs = {
        "content": now - timedelta(days=settings.message_retention_days),
        "payload": now - timedelta(days=settings.event_retention_days),
        "batch": BATCH,
    }
    total = 0
    for _ in range(ROUNDS):
        with SessionLocal() as db:
            found = db.execute(text("select purge_old_data(:content, :payload, :batch)"), cutoffs).scalar() or 0
            db.commit()
        total += found
        if not found:
            break
    logger.info("retention removed or emptied %s rows", total)
    return total
