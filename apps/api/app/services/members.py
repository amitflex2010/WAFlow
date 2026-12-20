"""Who belongs to a business and what they may do."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from app.core.context import TenantContext
from app.core.errors import ApiError
from app.models.tables import EmailToken, TenantUser, User
from app.repositories import members, tenant
from app.services import audit, tokens

INVITATION_DAYS = 7
INVITATIONS_PER_DAY = 10


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "No such record.")


def _guard(context: TenantContext, owners: int, before: str, after: str | None) -> None:
    """Only an owner may grant or take away ownership, and one owner must always remain."""
    if (before == "owner") != (after == "owner") and context.role != "owner":
        raise ApiError(403, "forbidden", "Only an owner can change who owns the business.")
    if before == "owner" and after != "owner" and owners <= 1:
        raise ApiError(409, "last_owner", "The business needs at least one owner.")


def _locked(context: TenantContext, member_id: uuid.UUID) -> tuple[int, TenantUser]:
    # Owners are locked first, in a fixed order, so two demotions at once cannot deadlock.
    owners = members.lock_owner_count(context)
    membership = members.lock_member(context, member_id)
    if membership is None:
        raise _not_found()
    return owners, membership


def change_role(context: TenantContext, member_id: uuid.UUID, role: str) -> None:
    owners, membership = _locked(context, member_id)
    before = membership.role
    _guard(context, owners, before, role)
    membership.role = role
    audit.by(context, "member.role_changed", "member", member_id, before=before, after=role)
    context.db.commit()


def remove(context: TenantContext, member_id: uuid.UUID) -> None:
    owners, membership = _locked(context, member_id)
    _guard(context, owners, membership.role, None)
    email = context.db.get_one(User, membership.user_id).email
    tokens.expire_unused(context.db, tokens.INVITATION, email, context.tenant_id)
    context.db.delete(membership)
    audit.by(context, "member.removed", "member", member_id, role=membership.role)
    context.db.commit()


def invite(context: TenantContext, email: str, role: str) -> tuple[str, EmailToken]:
    """Return the token for the link and the invitation row. Commits."""
    if role == "owner" and context.role != "owner":
        raise ApiError(403, "forbidden", "Only an owner can invite another owner.")
    if any(member.email == email for member in members.list_members(context)):
        raise ApiError(409, "already_member", "That person is already a member.")
    day = timedelta(days=1)
    if tokens.recent(context.db, tokens.INVITATION, email, day, context.tenant_id) >= INVITATIONS_PER_DAY:
        raise ApiError(429, "too_many_invitations", "Too many invitations to that address today.")
    token, row = tokens.issue(
        context.db,
        tokens.INVITATION,
        email,
        timedelta(days=INVITATION_DAYS),
        tenant_id=context.tenant_id,
        role=role,
    )
    context.db.flush()
    audit.by(context, "member.invited", "invitation", row.id, role=role)
    context.db.commit()
    return token, row


def revoke_invitation(context: TenantContext, invitation_id: uuid.UUID) -> None:
    row = tenant.pending_invitation(context, invitation_id)
    if row is None:
        raise _not_found()
    row.expires_at = datetime.now(UTC)
    audit.by(context, "member.invitation_revoked", "invitation", invitation_id)
    context.db.commit()


def join(context: TenantContext, user: User, role: str) -> None:
    """Accept an invitation. The caller commits."""
    if members.find_by_user(context.db, context.tenant_id, user.id):
        raise ApiError(409, "already_member", "You are already a member of this business.")
    membership = TenantUser(id=uuid.uuid4(), tenant_id=context.tenant_id, user_id=user.id, role=role)
    try:
        with context.db.begin_nested():
            context.db.add(membership)
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) != "23505":
            raise
        # Said only to the invited person, so no business learns that the address is used elsewhere.
        raise ApiError(
            409, "one_business", "This email already belongs to a business. Ask to be invited with a different email."
        ) from None
    tokens.expire_unused(context.db, tokens.INVITATION, user.email, context.tenant_id)
    audit.by(context, "member.joined", "member", membership.id, role=role)
