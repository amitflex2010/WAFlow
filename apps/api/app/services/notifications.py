"""Tell staff a conversation is waiting for a person. The email says nothing about the customer."""

import uuid

from sqlalchemy import select

from app.core.config import settings
from app.core.context import tenant_session
from app.models.tables import Conversation, Tenant, TenantUser, User
from app.services import email
from app.services.inbox import REPLIERS


def handoff(tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    with tenant_session(tenant_id, "worker") as context:
        waiting = context.db.scalar(
            select(Conversation.id).where(
                Conversation.tenant_id == tenant_id,
                Conversation.id == conversation_id,
                Conversation.status == "human_required",
            )
        )
        if waiting is None:  # someone already took it
            return
        business = context.db.get_one(Tenant, tenant_id).name
        recipients = context.db.scalars(
            select(User.email)
            .join(TenantUser, TenantUser.user_id == User.id)
            .where(
                TenantUser.tenant_id == tenant_id,
                TenantUser.status == "active",
                TenantUser.role.in_(REPLIERS),
                User.status == "active",
            )
        ).all()
    for address in recipients:
        email.send(
            address,
            f"A conversation is waiting for a person - {business}",
            f"A WhatsApp conversation needs a person to reply.\n\nOpen the inbox: {settings.app_url}/inbox\n",
        )
