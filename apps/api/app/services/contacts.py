from sqlalchemy import select, text

from app.core.context import TenantContext
from app.models.tables import Contact, Conversation


def lock(context: TenantContext, key: str) -> None:
    """Held until the transaction ends, so two workers cannot create the same thing."""
    context.db.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"{context.tenant_id}:{key}"}
    )


def _share_consent(one: Contact, other: Contact) -> None:
    """Two records turn out to be one person: what they said last about messages applies to both."""
    known = [c for c in (one, other) if c.consent_updated_at]
    if not known:
        return
    latest = max(known, key=lambda c: c.consent_updated_at)  # type: ignore[arg-type, return-value]
    for contact in (one, other):
        contact.consent_status = latest.consent_status
        contact.consent_source = latest.consent_source
        contact.consent_updated_at = latest.consent_updated_at


def resolve(context: TenantContext, phone: str | None, user_id: str | None, name: str | None) -> Contact:
    """Find or create the contact. Either identity may be missing. The caller commits."""
    for key in sorted(k for k in (phone, user_id) if k):
        lock(context, f"contact:{key}")

    def find(column, value):
        if not value:
            return None
        return context.db.scalar(select(Contact).where(Contact.tenant_id == context.tenant_id, column == value))

    by_user, by_phone = find(Contact.provider_user_id, user_id), find(Contact.phone_e164, phone)
    contact = by_user or by_phone
    if by_user and by_phone and by_user is not by_phone:
        _share_consent(by_user, by_phone)
    if contact is None:
        contact = Contact(tenant_id=context.tenant_id, phone_e164=phone, provider_user_id=user_id)
        context.db.add(contact)
    else:
        if phone and by_phone is None:
            contact.phone_e164 = phone
        if user_id and by_user is None:
            contact.provider_user_id = user_id
    if name:
        contact.display_name = name[:200]
    context.db.flush()
    return contact


def open_conversation(context: TenantContext, contact: Contact) -> Conversation:
    """The contact's one active conversation. Call after resolve(), which holds the lock."""
    conversation = context.db.scalar(
        select(Conversation).where(
            Conversation.tenant_id == context.tenant_id,
            Conversation.contact_id == contact.id,
            Conversation.channel == "whatsapp",
            Conversation.status.not_in(("resolved", "closed")),
        )
    )
    if conversation is None:
        conversation = Conversation(tenant_id=context.tenant_id, contact_id=contact.id)
        context.db.add(conversation)
        context.db.flush()
    return conversation
