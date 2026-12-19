"""Run the assistant for one inbound message.

Three steps, so that no transaction or lock is held while the model thinks:
prepare (decide whether to answer and gather context), think (the graph), finish (check again, then write).
"""

import logging
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select

from app.core.config import settings
from app.core.context import TenantContext, tenant_session
from app.core.correlation import set_correlation_id
from app.integrations.llm.base import LLMError
from app.integrations.llm.openai import OpenAIProvider
from app.models.tables import (
    Agent,
    AgentPromptVersion,
    AgentRun,
    Contact,
    Conversation,
    LlmUsage,
    Message,
    Tenant,
)
from app.services import audit, billing, contacts, model_keys, retrieval
from app.services.agent.config import PolicyConfig
from app.services.agent.graph import AgentInput, AgentOutput, run_graph
from app.workers import queue, retry

logger = logging.getLogger("app.agent")

MAX_ATTEMPTS = 3
STALE_AFTER = timedelta(minutes=15)
REPLIES_PER_HOUR = 20
MAX_HISTORY_TEXT = 2000
HELD_BY_A_PERSON = ("human_required", "human_active", "resolved", "closed")


def configured(context: TenantContext, model: str | None = None) -> bool:
    return bool((model or settings.llm_model) and model_keys.available(context))


def create_run(
    context: TenantContext, conversation: Conversation, contact: Contact, message: Message
) -> uuid.UUID | None:
    """In the transaction that stores the message: note that it wants an answer. The caller publishes."""
    if not message.text_body or message.message_type not in ("text", "button", "interactive"):
        return None
    if not contact.phone_e164 or contact.consent_status == "opted_out":
        return None
    if message.text_body.strip().lower() in ("stop", "unsubscribe", "start"):
        return None
    if conversation.status in HELD_BY_A_PERSON:
        return None
    tenant = context.db.get(Tenant, context.tenant_id)
    agent = context.db.scalar(select(Agent).where(Agent.tenant_id == context.tenant_id, Agent.status == "active"))
    if tenant is None or tenant.status != "active" or agent is None or agent.active_version_id is None:
        return None
    if not configured(context, agent.default_model):
        return None
    run = AgentRun(
        id=uuid.uuid4(),
        tenant_id=context.tenant_id,
        agent_id=agent.id,
        prompt_version_id=agent.active_version_id,
        conversation_id=conversation.id,
        inbound_message_id=message.id,
        correlation_id=message.correlation_id,
    )
    context.db.add(run)
    return run.id


def _pending(context: TenantContext, run_id: uuid.UUID, lock: bool = False) -> AgentRun | None:
    query = select(AgentRun).where(
        AgentRun.tenant_id == context.tenant_id, AgentRun.id == run_id, AgentRun.status == "pending"
    )
    return context.db.scalar(query.with_for_update() if lock else query)


def _obsolete(context: TenantContext, run: AgentRun) -> str | None:
    """Why this run should no longer produce a message."""
    message = context.db.get(Message, run.inbound_message_id)
    conversation = context.db.get(Conversation, run.conversation_id)
    assert message and conversation
    contact = context.db.get(Contact, conversation.contact_id)
    tenant = context.db.get(Tenant, context.tenant_id)
    agent = context.db.get(Agent, run.agent_id)
    assert contact and tenant and agent
    if conversation.status in HELD_BY_A_PERSON or contact.consent_status == "opted_out":
        return "skipped"
    if tenant.status != "active" or agent.status != "active":
        return "skipped"
    newer = context.db.scalar(
        select(func.count())
        .select_from(AgentRun)
        .join(Message, Message.id == AgentRun.inbound_message_id)
        .where(
            AgentRun.tenant_id == context.tenant_id,
            AgentRun.conversation_id == run.conversation_id,
            # Meta stamps to the second: within one, the order we received them decides.
            or_(
                Message.created_at > message.created_at,
                and_(Message.created_at == message.created_at, AgentRun.created_at > run.created_at),
            ),
        )
    )
    if newer:
        return "superseded"
    if datetime.now(UTC) - message.created_at > STALE_AFTER:
        return "stale"
    return None


def _history(context: TenantContext, run: AgentRun, limit: int) -> list[tuple[str, str]]:
    message = context.db.get(Message, run.inbound_message_id)
    assert message
    found = context.db.scalars(
        select(Message)
        .where(
            Message.tenant_id == context.tenant_id,
            Message.conversation_id == run.conversation_id,
            Message.text_body.is_not(None),
            func.coalesce(Message.provider_status, "") != "failed",
            # Replies are stamped by our clock and questions by Meta's, so compare only the questions.
            (Message.direction == "outbound") | (Message.created_at <= message.created_at),
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit)
    ).all()
    history = [
        ("user" if m.direction == "inbound" else "assistant", (m.text_body or "")[:MAX_HISTORY_TEXT])
        for m in reversed(found)
        if m.id != message.id
    ]
    return history + [("user", (message.text_body or "")[:MAX_HISTORY_TEXT])]


def _over_limit(context: TenantContext, conversation_id: uuid.UUID) -> bool:
    count = context.db.scalar(
        select(func.count())
        .select_from(Message)
        .where(
            Message.tenant_id == context.tenant_id,
            Message.conversation_id == conversation_id,
            Message.source == "ai",
            Message.created_at > datetime.now(UTC) - timedelta(hours=1),
        )
    )
    return (count or 0) >= REPLIES_PER_HOUR


def build_input(
    context: TenantContext, agent: Agent, version: AgentPromptVersion, history: list[tuple[str, str]], controlled: bool
) -> AgentInput:
    tenant = context.db.get(Tenant, context.tenant_id)
    assert tenant
    return AgentInput(
        system_prompt=version.system_prompt,
        policy=PolicyConfig(**version.policy_config),
        timezone=tenant.timezone,
        locale=tenant.locale,
        history=history,
        model=agent.default_model or settings.llm_model,
        temperature=agent.temperature,
        controlled=controlled,
    )


def usage(context: TenantContext, request: AgentInput, result, **where) -> None:
    """One row per model call. `result` is a Completion or an LLMError. The caller commits."""
    failed = isinstance(result, LLMError)
    context.db.add(
        LlmUsage(
            tenant_id=context.tenant_id,
            provider="openai",
            model=request.model if failed else result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            latency_ms=result.latency_ms,
            error_code=result.code if failed else None,
            **where,
        )
    )


def _lock_conversation(context: TenantContext, run_id: uuid.UUID) -> tuple[AgentRun, Conversation] | None:
    """Take the same lock receiving does, so a message cannot slip in between the checks and the write."""
    run = _pending(context, run_id)
    if run is None:
        return None
    conversation = context.db.get(Conversation, run.conversation_id)
    assert conversation
    contact = context.db.get(Contact, conversation.contact_id)
    assert contact
    for key in sorted(k for k in (contact.phone_e164, contact.provider_user_id) if k):
        contacts.lock(context, f"contact:{key}")
    run = _pending(context, run_id, lock=True)
    if run is None:
        return None
    # Held until the write commits, so a person taking over cannot slip in between the checks and the write.
    context.db.refresh(conversation, with_for_update={"key_share": True})
    context.db.refresh(contact)
    return run, conversation


def _reply(context: TenantContext, run: AgentRun, conversation: Conversation, body: str) -> None:
    """Queue the reply from the number the message came in on; sending checks consent and the account again."""
    inbound = context.db.get(Message, run.inbound_message_id)
    assert inbound
    message = Message(
        id=uuid.uuid4(),
        tenant_id=context.tenant_id,
        conversation_id=conversation.id,
        whatsapp_account_id=inbound.whatsapp_account_id,
        direction="outbound",
        message_type="text",
        text_body=body,
        source="ai",
        provider_status="queued",
        detail={"run_id": str(run.id), "prompt_version_id": str(run.prompt_version_id)},
        correlation_id=run.correlation_id,
    )
    context.db.add(message)
    context.db.flush()
    run.reply_message_id = message.id
    conversation.last_message_at = datetime.now(UTC)


def _finish(context: TenantContext, run: AgentRun, conversation: Conversation, output: AgentOutput) -> None:
    run.action, run.intent, run.knowledge = output.action, output.intent, output.knowledge
    if output.reply_text:
        _reply(context, run, conversation, output.reply_text)
        conversation.status = "human_required" if output.action == "handoff" else "ai_active"
    elif output.action == "handoff":
        conversation.status = "human_required"
    if conversation.status == "human_required":
        conversation.handoff_reason = (output.handoff_reason or "handoff")[:60]
        conversation.handoff_at = datetime.now(UTC)
        audit.by(context, "conversation.handoff", "conversation", conversation.id, reason=output.handoff_reason)


def _give_up(
    context: TenantContext, run: AgentRun, conversation: Conversation, policy: PolicyConfig, code: str
) -> None:
    """The customer is told a person will reply, and the conversation waits for one."""
    run.status, run.error_code, run.action = "failed", code[:60], "handoff"
    _finish(context, run, conversation, AgentOutput("handoff", policy.fallback_message, run.intent, code))
    logger.warning("run %s failed (%s)", run.id, code)


def _hand_off_unpaid(
    context: TenantContext, run: AgentRun, conversation: Conversation, policy: PolicyConfig, code: str
) -> None:
    """The plan does not cover this chat: a person takes it. Nothing failed, so it is not a failed job."""
    run.status, run.error_code = "skipped", code
    _finish(context, run, conversation, AgentOutput("handoff", policy.fallback_message, run.intent, code))


@dataclass(frozen=True)
class Job:
    """What a worker needs while no transaction is open."""

    request: AgentInput
    attempt: int
    llm: OpenAIProvider
    key_source: str
    where: dict  # what the usage rows are for


def _prepare(tenant_id: uuid.UUID, run_id: uuid.UUID) -> tuple[Job | None, uuid.UUID | None]:
    """(what to do, a conversation with a message to send)."""
    with tenant_session(tenant_id, "worker") as context:
        locked = _lock_conversation(context, run_id)
        if locked is None:
            return None, None
        run, conversation = locked
        if run.next_attempt_at and run.next_attempt_at > datetime.now(UTC):
            return None, None
        set_correlation_id(run.correlation_id or "")
        if reason := _obsolete(context, run):
            run.status = reason
            context.db.commit()
            return None, None
        agent = context.db.get(Agent, run.agent_id)
        version = context.db.get(AgentPromptVersion, run.prompt_version_id)
        assert agent and version
        policy = PolicyConfig(**version.policy_config)
        code = (
            "reply_limit"
            if _over_limit(context, conversation.id)
            else "attempts_exhausted"
            if run.attempts >= MAX_ATTEMPTS
            else None
        )
        if code:
            _give_up(context, run, conversation, policy, code)
            conversation_id = conversation.id
            context.db.commit()
            queue.publish("notify.handoff", conversation_id, tenant_id)
            return None, conversation_id
        claimed, warn = billing.claim(context, conversation.id)
        if claimed != "ok":
            _hand_off_unpaid(context, run, conversation, policy, claimed)
            conversation_id = conversation.id
            context.db.commit()
            queue.publish("notify.handoff", conversation_id, tenant_id)
            return None, conversation_id
        run.attempts += 1
        run.model = agent.default_model or settings.llm_model
        request = build_input(context, agent, version, _history(context, run, policy.history_messages), False)
        llm, key_source = model_keys.provider(context)
        where = {
            "run_id": run.id,
            "attempt": run.attempts,
            "agent_id": run.agent_id,
            "prompt_version_id": run.prompt_version_id,
            "conversation_id": run.conversation_id,
        }
        context.db.commit()
        if warn:
            queue.publish("notify.usage", tenant_id)
        return Job(request, run.attempts, llm, key_source, where), None


def question(history: list[tuple[str, str]]) -> str:
    """What to search for: the last two things the customer said, so a follow-up keeps its subject."""
    return "\n".join([text for role, text in history if role == "user"][-2:])


def _record(
    tenant_id: uuid.UUID,
    run_id: uuid.UUID,
    job: Job,
    result: AgentOutput | Exception,
    sources: list[str],
) -> tuple[uuid.UUID | None, float | None]:
    """Write what happened, if it still matters. Returns (conversation to send, seconds until retry)."""
    with tenant_session(tenant_id, "worker") as context:
        locked = _lock_conversation(context, run_id)
        row = locked[0] if locked else context.db.get(AgentRun, run_id)
        assert row
        call = result.completion if isinstance(result, AgentOutput) else result
        if call is not None and not (isinstance(call, LLMError) and call.metered):
            usage(
                context,
                job.request,
                call,
                key_source=job.key_source,
                **job.where,
            )
            model_keys.note(context, job.key_source, call.code if isinstance(call, LLMError) else None)
        send, wait, waiting = None, None, None
        if locked:
            run, conversation = locked
            if reason := _obsolete(context, run):
                run.status = reason
            elif isinstance(result, AgentOutput):
                run.status, run.error_code, run.sources = "succeeded", None, sources
                _finish(context, run, conversation, result)
                send = conversation.id if run.reply_message_id else None
            else:
                code = result.code if isinstance(result, LLMError) else type(result).__name__
                retryable = result.retryable if isinstance(result, LLMError) else True
                if retryable and run.attempts < MAX_ATTEMPTS:
                    wait = retry.backoff(run.attempts)
                    run.error_code, run.next_attempt_at = code[:60], retry.after(wait)
                else:
                    _give_up(context, run, conversation, job.request.policy, code)
                    send = conversation.id
            if conversation.status == "human_required" and run.status in ("succeeded", "failed"):
                waiting = conversation.id
        context.db.commit()
    if waiting:
        queue.publish("notify.handoff", waiting, tenant_id)
    return send, wait


def run(tenant_id: uuid.UUID, run_id: uuid.UUID) -> None:
    """Answer one message once. A second run of the same job does nothing."""
    job, send = _prepare(tenant_id, run_id)
    if job is not None:
        result: AgentOutput | Exception
        sources: list[str] = []
        try:
            asked = question(job.request.history)
            excerpts = retrieval.search(tenant_id, job.llm, job.key_source, asked, **job.where)
            sources = list(dict.fromkeys(str(e.document_id) for e in excerpts))
            request = replace(job.request, excerpts=tuple((e.filename, e.text) for e in excerpts))
            result = run_graph(request, job.llm)
        except Exception as error:  # reported by type or code only
            result = error
        send, wait = _record(tenant_id, run_id, job, result, sources)
        if wait is not None:
            queue.publish("agent.run", run_id, tenant_id, countdown=wait)
    if send:
        queue.publish("outbound.deliver", send, tenant_id)
