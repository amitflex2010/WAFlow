"""Creating, versioning, activating and trying assistants."""

import uuid
from dataclasses import replace

from sqlalchemy import select

from app.core.context import TenantContext
from app.core.errors import ApiError
from app.integrations.llm.base import LLMError
from app.models.tables import Agent, AgentPromptVersion
from app.schemas.agents import AgentIn, AgentOut, AgentPatch, TestOut, VersionOut
from app.services import audit, billing, model_keys, retrieval, throttle
from app.services.agent import runtime
from app.services.agent.config import PolicyConfig
from app.services.agent.graph import run_graph

TESTS_PER_WINDOW = 30


def _get(context: TenantContext, agent_id: uuid.UUID, lock: bool = False) -> Agent:
    query = select(Agent).where(Agent.tenant_id == context.tenant_id, Agent.id == agent_id)
    agent = context.db.scalar(query.with_for_update() if lock else query)
    if agent is None:
        raise ApiError(404, "not_found", "No such agent.")
    return agent


def versions(context: TenantContext, agent_id: uuid.UUID) -> list[AgentPromptVersion]:
    """Newest first."""
    _get(context, agent_id)
    query = select(AgentPromptVersion).where(
        AgentPromptVersion.tenant_id == context.tenant_id, AgentPromptVersion.agent_id == agent_id
    )
    return list(context.db.scalars(query.order_by(AgentPromptVersion.version.desc())))


def version_out(version: AgentPromptVersion) -> VersionOut:
    return VersionOut(
        version=version.version, system_prompt=version.system_prompt, policy=PolicyConfig(**version.policy_config)
    )


def out(context: TenantContext, agent: Agent) -> AgentOut:
    all_versions = versions(context, agent.id)
    active = next((v.version for v in all_versions if v.id == agent.active_version_id), None)
    return AgentOut(
        id=agent.id,
        name=agent.name,
        status=agent.status,
        default_model=agent.default_model,
        temperature=agent.temperature,
        active_version=active,
        latest=version_out(all_versions[0]),
    )


def listing(context: TenantContext) -> list[AgentOut]:
    query = select(Agent).where(Agent.tenant_id == context.tenant_id).order_by(Agent.created_at, Agent.id)
    return [out(context, agent) for agent in context.db.scalars(query)]


def get(context: TenantContext, agent_id: uuid.UUID) -> AgentOut:
    return out(context, _get(context, agent_id))


def _add_version(context: TenantContext, agent: Agent, number: int, prompt: str, policy: PolicyConfig) -> None:
    context.db.add(
        AgentPromptVersion(
            tenant_id=context.tenant_id,
            agent_id=agent.id,
            version=number,
            system_prompt=prompt,
            policy_config=policy.model_dump(),
            created_by=context.actor_id,
        )
    )
    context.db.flush()


def create(context: TenantContext, body: AgentIn) -> AgentOut:
    billing.check_agent_room(context)
    agent = Agent(
        id=uuid.uuid4(),
        tenant_id=context.tenant_id,
        name=body.name,
        default_model=body.default_model,
        temperature=body.temperature,
    )
    context.db.add(agent)
    context.db.flush()
    _add_version(context, agent, 1, body.system_prompt, body.policy)
    audit.by(context, "agent.created", "agent", agent.id)
    context.db.commit()
    return out(context, agent)


def update(context: TenantContext, agent_id: uuid.UUID, body: AgentPatch) -> AgentOut:
    agent = _get(context, agent_id, lock=True)  # two edits must not take the same version number
    sent = body.model_fields_set
    if body.name is not None:
        agent.name = body.name
    if "default_model" in sent:
        agent.default_model = body.default_model
    if "temperature" in sent:
        agent.temperature = body.temperature
    if body.status:
        agent.status = body.status
    if body.system_prompt is not None or body.policy is not None:
        latest = versions(context, agent.id)[0]
        policy = PolicyConfig(**latest.policy_config)
        if body.policy is not None:
            # Only the settings that were sent: the rest carry over.
            policy = PolicyConfig(**(policy.model_dump() | body.policy.model_dump(exclude_unset=True)))
        _add_version(context, agent, latest.version + 1, body.system_prompt or latest.system_prompt, policy)
    audit.by(context, "agent.updated", "agent", agent.id, fields=sorted(sent))
    context.db.commit()
    return out(context, agent)


def _version(context: TenantContext, agent_id: uuid.UUID, number: int | None) -> AgentPromptVersion:
    for version in versions(context, agent_id):
        if number is None or version.version == number:
            return version
    raise ApiError(404, "not_found", "No such version.")


def activate(context: TenantContext, agent_id: uuid.UUID, number: int | None) -> AgentOut:
    agent = _get(context, agent_id, lock=True)
    version = _version(context, agent.id, number)
    if not runtime.configured(context, agent.default_model):
        raise ApiError(409, "llm_not_configured", "No AI model is set up on this server.")
    for other in context.db.scalars(
        select(Agent).where(Agent.tenant_id == context.tenant_id, Agent.status == "active", Agent.id != agent.id)
    ):
        other.status = "inactive"
    context.db.flush()  # before this one becomes the active one
    agent.status, agent.active_version_id = "active", version.id
    audit.by(context, "agent.activated", "agent", agent.id, version=version.version)
    context.db.commit()
    return out(context, agent)


def try_out(context: TenantContext, agent_id: uuid.UUID, message: str, number: int | None) -> TestOut:
    """Ask the assistant as a customer would. Nothing is sent or stored except what it cost."""
    agent = _get(context, agent_id)
    version = _version(context, agent.id, number)
    who = str(context.tenant_id)
    if throttle.blocked("agent_test", who, TESTS_PER_WINDOW):
        raise ApiError(429, "too_many_tests", "Too many tries. Wait a few minutes.")
    throttle.record_failure("agent_test", who)  # it counts every call: each one costs money
    request = runtime.build_input(context, agent, version, [("user", message)], controlled=False)
    llm, key_source = model_keys.provider(context)
    where = {"agent_id": agent.id, "prompt_version_id": version.id, "key_source": key_source}
    context.db.commit()  # hold no transaction while the model thinks

    try:
        excerpts = retrieval.search(context.tenant_id, llm, key_source, message, agent_id=agent_id)
        request = replace(request, excerpts=tuple((e.filename, e.text) for e in excerpts))
        result = run_graph(request, llm)
    except LLMError as error:
        if not error.metered:
            runtime.usage(context, request, error, **where)
        model_keys.note(context, key_source, error.code)
        context.db.commit()
        raise ApiError(502, f"llm_{error.code}", "The AI model did not give an answer.") from None
    assert result.completion
    runtime.usage(context, request, result.completion, **where)
    model_keys.note(context, key_source, None)
    context.db.commit()
    return TestOut(
        action=result.action,
        reply_text=result.reply_text,
        intent=result.intent,
        handoff_reason=result.handoff_reason,
        version=version.version,
        sources=list(dict.fromkeys(e.filename for e in excerpts)),
        input_tokens=result.completion.input_tokens,
        output_tokens=result.completion.output_tokens,
    )
