"""Plans, what a business has paid for, and how much of it is used. All plan checks live here."""

import calendar
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select, text

from app.core.context import TenantContext
from app.core.errors import ApiError
from app.models.tables import Agent, LlmUsage, Message, Payment, Subscription, SubscriptionPlan, Tenant
from app.schemas.billing import Billing, PaymentIn, PaymentOut, PlanOut, TokenCounts, WhatsAppCounts
from app.services import audit, contacts

NEAR_PERCENT = 80


def add_months(moment: datetime, months: int) -> datetime:
    """The same day of the month, or its last day when that month is shorter."""
    year, month = divmod(moment.year * 12 + moment.month - 1 + months, 12)
    month += 1
    return moment.replace(year=year, month=month, day=min(moment.day, calendar.monthrange(year, month)[1]))


Status = Literal["none", "active", "expired", "cancelled"]


@dataclass(frozen=True)
class Standing:
    """Where a business stands right now."""

    status: Status
    subscription: Subscription | None
    plan: SubscriptionPlan | None
    window_start: datetime
    window_end: datetime
    limit: int | None  # AI conversations in this window; None is no limit


def _zone(name: str | None) -> tzinfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def _calendar_month(context: TenantContext, now: datetime) -> tuple[datetime, datetime]:
    zone = context.db.scalar(select(Tenant.timezone).where(Tenant.id == context.tenant_id))
    start = now.astimezone(_zone(zone)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start, add_months(start, 1)


def standing(context: TenantContext, now: datetime | None = None) -> Standing:
    now = now or datetime.now(UTC)
    subscription = context.db.get(Subscription, context.tenant_id)
    if subscription is None:
        start, end = _calendar_month(context, now)
        return Standing("none", None, None, start, end, None)
    plan = context.db.get_one(SubscriptionPlan, subscription.plan_id)
    begun = subscription.current_period_start.astimezone(UTC)
    status: Status = (
        "cancelled"
        if subscription.status == "cancelled"
        else "expired"
        if subscription.current_period_end <= now
        else "active"
    )
    months = (now.year - begun.year) * 12 + now.month - begun.month
    if add_months(begun, months) > now:
        months -= 1
    months = max(months, 0)
    limit = plan.entitlements.get("included_ai_conversations") if status == "active" else 0
    return Standing(status, subscription, plan, add_months(begun, months), add_months(begun, months + 1), limit)


def claim(context: TenantContext, conversation_id: uuid.UUID) -> tuple[str, bool]:
    """Count this conversation in the current window. Returns ("ok" | "plan_limit", a warning is due).

    The counter's row lock is what stops two chats taking the last place. The caller commits.
    """
    now = standing(context)
    key = {"t": context.tenant_id, "p": now.window_start, "c": conversation_id}
    db = context.db
    db.execute(text("insert into usage_periods (tenant_id, period_start) values (:t, :p) on conflict do nothing"), key)
    counted = "select 1 from counted_conversations where tenant_id = :t and period_start = :p and conversation_id = :c"
    # A cancelled or expired plan answers nobody, counted or not.
    if now.status in ("cancelled", "expired"):
        return "plan_limit", False
    if db.execute(text(counted), key).first():
        return "ok", False
    used = db.execute(
        text(
            "update usage_periods set used = used + 1 where tenant_id = :t and period_start = :p"
            " and (cast(:l as integer) is null or used < :l) returning used"
        ),
        key | {"l": now.limit},
    ).scalar()
    if used is None:
        return "plan_limit", False
    db.execute(
        text("insert into counted_conversations (tenant_id, period_start, conversation_id) values (:t, :p, :c)"), key
    )
    if not now.limit:
        return "ok", False
    level = 100 if used >= now.limit else NEAR_PERCENT if used * 100 >= now.limit * NEAR_PERCENT else 0
    warn = db.execute(
        text(
            "update usage_periods set warned_percent = :w where tenant_id = :t and period_start = :p"
            " and warned_percent < :w returning 1"
        ),
        key | {"w": level},
    ).first()
    return "ok", warn is not None


def check_agent_room(context: TenantContext) -> None:
    """Refuse one agent more than the plan allows."""
    plan = standing(context).plan
    allowed = plan.entitlements.get("max_agents") if plan else None
    if allowed is None:
        return
    contacts.lock(context, "agents")  # two requests must not both see room for one
    have = context.db.scalar(select(func.count()).select_from(Agent).where(Agent.tenant_id == context.tenant_id))
    if (have or 0) >= allowed:
        raise ApiError(409, "plan_limit", f"Your plan allows {allowed} agent(s).")


def plan_out(plan: SubscriptionPlan) -> PlanOut:
    return PlanOut(
        id=plan.id,
        code=plan.code,
        name=plan.name,
        price_minor_units=plan.price_minor_units,
        currency=plan.currency,
        included_ai_conversations=plan.entitlements.get("included_ai_conversations"),
        max_agents=plan.entitlements.get("max_agents"),
        active=plan.active,
    )


def used_in(context: TenantContext, window_start: datetime) -> int:
    found = context.db.execute(
        text("select used from usage_periods where tenant_id = :t and period_start = :p"),
        {"t": context.tenant_id, "p": window_start},
    ).scalar()
    return found or 0


def payments(context: TenantContext) -> list[Payment]:
    query = select(Payment).where(Payment.tenant_id == context.tenant_id)
    return list(context.db.scalars(query.order_by(Payment.paid_at.desc(), Payment.receipt_number.desc())))


def summary(context: TenantContext) -> Billing:
    now = standing(context)
    used = used_in(context, now.window_start)
    warning: Literal["none", "near", "reached"] = "none"
    if now.limit is not None:
        warning = "reached" if used >= now.limit else "near" if used * 100 >= now.limit * NEAR_PERCENT else "none"

    def messages(*where) -> int:
        query = (
            select(func.count())
            .select_from(Message)
            .where(Message.tenant_id == context.tenant_id, Message.created_at >= now.window_start, *where)
        )
        return context.db.scalar(query) or 0

    tokens = {
        source: total
        for source, total in context.db.execute(
            select(LlmUsage.key_source, func.sum(LlmUsage.input_tokens + LlmUsage.output_tokens))
            .where(LlmUsage.tenant_id == context.tenant_id, LlmUsage.created_at >= now.window_start)
            .where(LlmUsage.eval_run_id.is_(None))
            .group_by(LlmUsage.key_source)
        ).all()
    }
    return Billing(
        status=now.status,
        plan=plan_out(now.plan) if now.plan else None,
        period_end=now.subscription.current_period_end if now.subscription else None,
        window_start=now.window_start,
        window_end=now.window_end,
        used=used,
        limit=now.limit,
        warning=warning,
        whatsapp=WhatsAppCounts(
            received=messages(Message.direction == "inbound"),
            sent=messages(Message.direction == "outbound"),
            templates=messages(Message.direction == "outbound", Message.message_type == "template"),
        ),
        tokens=TokenCounts(shared=tokens.get("shared", 0), own=tokens.get("tenant", 0)),
        payments=[PaymentOut.model_validate(p) for p in payments(context)],
    )


def _lock(context: TenantContext) -> None:
    """One change to a business's money at a time."""
    contacts.lock(context, "billing")


def record_payment(context: TenantContext, body: PaymentIn) -> PaymentOut:
    """Money received starts or extends the subscription. A reference counts once. Commits."""
    plan = context.db.get(SubscriptionPlan, body.plan_id)
    if plan is None:
        raise ApiError(404, "not_found", "No such plan.")
    if not plan.active:
        raise ApiError(409, "plan_inactive", "That plan is no longer offered.")
    _lock(context)
    repeated = select(Payment.id).where(Payment.tenant_id == context.tenant_id, Payment.reference == body.reference)
    if context.db.scalar(repeated):
        raise ApiError(409, "already_recorded", "A payment with this reference is already recorded.")
    # Meta stamps messages to the second, so a plan must not start part way through one.
    now = datetime.now(UTC).replace(microsecond=0)
    current = standing(context, now)
    subscription = current.subscription
    if subscription is None:
        subscription = Subscription(
            tenant_id=context.tenant_id,
            plan_id=plan.id,
            status="active",
            current_period_start=now,
            current_period_end=add_months(now, body.months),
        )
        context.db.add(subscription)
    elif current.status != "active":
        subscription.current_period_start = now
        subscription.current_period_end = add_months(now, body.months)
    else:
        subscription.current_period_end = add_months(subscription.current_period_end, body.months)
    subscription.plan_id, subscription.status = plan.id, "active"
    payment = Payment(
        id=uuid.uuid4(), tenant_id=context.tenant_id, currency=plan.currency, paid_at=now, **body.model_dump()
    )
    context.db.add(payment)
    audit.by(context, "billing.payment_recorded", "payment", payment.id, amount=body.amount_minor_units, plan=plan.code)
    context.db.flush()
    context.db.refresh(payment)
    out = PaymentOut.model_validate(payment)
    context.db.commit()
    return out


def refund(context: TenantContext, payment_id: uuid.UUID) -> None:
    """Take back the months a payment bought. Commits."""
    _lock(context)
    payment = context.db.scalar(select(Payment).where(Payment.tenant_id == context.tenant_id, Payment.id == payment_id))
    if payment is None:
        raise ApiError(404, "not_found", "No such payment.")
    if payment.status == "refunded":
        raise ApiError(409, "already_refunded", "This payment is already refunded.")
    payment.status, payment.refunded_at = "refunded", datetime.now(UTC)
    subscription = context.db.get(Subscription, context.tenant_id)
    # A payment from a plan that has since ended bought nothing of the current one.
    if subscription and payment.paid_at >= subscription.current_period_start:
        subscription.current_period_end = add_months(subscription.current_period_end, -payment.months)
    audit.by(context, "billing.payment_refunded", "payment", payment.id, amount=payment.amount_minor_units)
    context.db.commit()


def cancel(context: TenantContext) -> None:
    """End the plan now. Commits."""
    _lock(context)
    subscription = context.db.get(Subscription, context.tenant_id)
    if subscription is None:
        raise ApiError(404, "not_found", "This business has no subscription.")
    subscription.status = "cancelled"
    audit.by(context, "billing.cancelled", "subscription", context.tenant_id)
    context.db.commit()
