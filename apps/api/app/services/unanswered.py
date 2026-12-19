"""What customers asked that the business's documents could not answer, so they can add to them."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update

from app.core.context import TenantContext
from app.models.tables import AgentRun, Message
from app.schemas.quality import Unanswered
from app.services import audit

DAYS = 90
MOST = 100


def _open(tenant_id):
    return (
        AgentRun.tenant_id == tenant_id,
        AgentRun.status == "succeeded",
        AgentRun.knowledge == "not_found",
        AgentRun.unanswered_dismissed_at.is_(None),
    )


# The same blanks the request strips: Postgres alone would leave new lines.
_SAME = func.lower(func.btrim(Message.text_body, " \t\r\n"))


def listing(context: TenantContext) -> list[Unanswered]:
    """Newest first; the same words asked twice are one line."""
    query = (
        select(func.max(Message.text_body), func.count(), func.max(AgentRun.created_at).label("last"))
        .join(Message, Message.id == AgentRun.inbound_message_id)
        .where(*_open(context.tenant_id), AgentRun.created_at > datetime.now(UTC) - timedelta(days=DAYS))
        .group_by(_SAME)
        .order_by(func.max(AgentRun.created_at).desc())
        .limit(MOST)
    )
    return [
        Unanswered(question=q or "", times=times, last_asked=last) for q, times, last in context.db.execute(query).all()
    ]


def dismiss(context: TenantContext, question: str) -> None:
    """Take a question off the list, however many times it was asked. Commits."""
    asked = select(Message.id).where(Message.tenant_id == context.tenant_id, _SAME == func.lower(question.strip()))
    context.db.execute(
        update(AgentRun)
        .where(*_open(context.tenant_id), AgentRun.inbound_message_id.in_(asked))
        .values(unanswered_dismissed_at=datetime.now(UTC))
    )
    audit.by(context, "knowledge.question_dismissed", "tenant", context.tenant_id)
    context.db.commit()
