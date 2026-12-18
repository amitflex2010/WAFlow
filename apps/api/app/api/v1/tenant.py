"""The signed-in person's current business. The tenant always comes from the session, never the request."""

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends

from app.api.deps import require
from app.core.config import settings
from app.core.context import TenantContext
from app.repositories import members as member_repository
from app.repositories import tenant as repository
from app.schemas.tenant import (
    AuditOut,
    InvitationIn,
    InvitationOut,
    MemberOut,
    RoleChange,
    SettingsIn,
    SettingsOut,
    TenantOut,
    TenantUpdate,
)
from app.services import email, members, tenants

router = APIRouter(prefix="/api/v1/tenant", tags=["tenant"])


@router.get("", response_model=TenantOut)
def get_tenant(context: TenantContext = Depends(require("tenant.read"))):
    return repository.get_tenant(context)


@router.patch("", response_model=TenantOut)
def update_tenant(body: TenantUpdate, context: TenantContext = Depends(require("tenant.update"))):
    return tenants.update(context, body.model_dump(exclude_unset=True, exclude_none=True))


def _settings(context: TenantContext) -> SettingsOut:
    return SettingsOut(settings={k: row.setting_value for k, row in repository.settings_of(context).items()})


@router.get("/settings", response_model=SettingsOut)
def get_settings(context: TenantContext = Depends(require("settings.read"))):
    return _settings(context)


@router.put("/settings", response_model=SettingsOut)
def put_settings(body: SettingsIn, context: TenantContext = Depends(require("settings.manage"))):
    tenants.put_settings(context, body.settings)
    return _settings(context)


@router.get("/members", response_model=list[MemberOut])
def list_members(context: TenantContext = Depends(require("members.read"))):
    return member_repository.list_members(context)


@router.patch("/members/{member_id}", response_model=MemberOut)
def change_role(member_id: uuid.UUID, body: RoleChange, context: TenantContext = Depends(require("members.manage"))):
    members.change_role(context, member_id, body.role)
    return member_repository.get_member(context, member_id)


@router.delete("/members/{member_id}", status_code=204)
def remove_member(member_id: uuid.UUID, context: TenantContext = Depends(require("members.manage"))):
    members.remove(context, member_id)


@router.get("/invitations", response_model=list[InvitationOut])
def list_invitations(context: TenantContext = Depends(require("members.manage"))):
    return repository.pending_invitations(context)


@router.post("/invitations", status_code=201, response_model=InvitationOut)
def invite(
    body: InvitationIn,
    background: BackgroundTasks,
    context: TenantContext = Depends(require("members.manage")),
):
    token, row = members.invite(context, body.email, body.role)
    business = repository.get_tenant(context).name
    background.add_task(
        email.send,
        body.email,
        f"You are invited to {business} on WAFlow AI",
        f"Use this link to join. It works once and expires in {members.INVITATION_DAYS} days.\n\n"
        f"{settings.app_url}/accept-invitation?token={token}",
    )
    return row


@router.delete("/invitations/{invitation_id}", status_code=204)
def revoke_invitation(invitation_id: uuid.UUID, context: TenantContext = Depends(require("members.manage"))):
    members.revoke_invitation(context, invitation_id)


@router.get("/audit-logs", response_model=list[AuditOut])
def audit_logs(context: TenantContext = Depends(require("audit.read"))):
    return repository.recent_audit_logs(context)
