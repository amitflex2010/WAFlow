import uuid

from fastapi import APIRouter, Depends

from app.api.deps import require
from app.core.context import TenantContext
from app.schemas.agents import Activate, AgentIn, AgentOut, AgentPatch, TestIn, TestOut, VersionOut
from app.services import agents

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])


@router.get("", response_model=list[AgentOut])
def list_agents(context: TenantContext = Depends(require("agents.read"))):
    return agents.listing(context)


@router.post("", status_code=201, response_model=AgentOut)
def create_agent(body: AgentIn, context: TenantContext = Depends(require("agents.manage"))):
    return agents.create(context, body)


@router.get("/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: uuid.UUID, context: TenantContext = Depends(require("agents.read"))):
    return agents.get(context, agent_id)


@router.patch("/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: uuid.UUID, body: AgentPatch, context: TenantContext = Depends(require("agents.manage"))):
    return agents.update(context, agent_id, body)


@router.post("/{agent_id}/activate", response_model=AgentOut)
def activate_agent(agent_id: uuid.UUID, body: Activate, context: TenantContext = Depends(require("agents.manage"))):
    return agents.activate(context, agent_id, body.version)


@router.post("/{agent_id}/test", response_model=TestOut)
def test_agent(agent_id: uuid.UUID, body: TestIn, context: TenantContext = Depends(require("agents.manage"))):
    return agents.try_out(context, agent_id, body.message, body.version)


@router.get("/{agent_id}/versions", response_model=list[VersionOut])
def list_versions(agent_id: uuid.UUID, context: TenantContext = Depends(require("agents.read"))):
    return [agents.version_out(v) for v in agents.versions(context, agent_id)]
