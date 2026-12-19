import threading
import time
import uuid
from datetime import UTC, datetime

import pytest
from agent_helpers import make_agent
from inbound_helpers import post_webhook, profile, text_message
from sqlalchemy import text

from app import cli
from app.core.context import tenant_session
from app.services import billing, whatsapp

PLATFORM = "/api/v1/platform"
OWNER, ROOT = "asha@example.com", "root@example.com"


@pytest.fixture
def shop(client, register, login, meta, jobs):
    """A business with an assistant and a number, and a super admin. Nobody signed in yet."""
    tenant_id = register()["tenant_id"]
    with tenant_session(tenant_id, "system") as context:
        whatsapp.connect(context, "900", "111", "t")
    make_agent(tenant_id)
    register(ROOT, "Platform")
    cli.main(["grant-platform-admin", ROOT])
    return tenant_id


@pytest.fixture
def plans(client, login, shop):
    login(ROOT)
    return {p["code"]: p for p in client.get(f"{PLATFORM}/plans").json()}


def pay(client, tenant_id, plan, reference="UPI-1", months=1, **changes):
    body = {"plan_id": plan["id"], "months": months, "amount_minor_units": plan["price_minor_units"]}
    body |= {"method": "upi", "reference": reference} | changes
    return client.post(f"{PLATFORM}/tenants/{tenant_id}/payments", json=body)


def small_plan(client, limit=2, **changes):
    body = {"code": f"small-{limit}", "name": "Small", "price_minor_units": 100}
    body |= {"included_ai_conversations": limit, "max_agents": 1} | changes
    response = client.post(f"{PLATFORM}/plans", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def summary(client, login, tenant_id):
    login(ROOT)
    return client.get(f"{PLATFORM}/tenants/{tenant_id}/billing").json()


def post(client, message_id, sender):
    who = f"IN.{sender}"
    message = text_message(message_id, "When do you open?", sender=sender, user_id=who, at=int(time.time()))
    post_webhook(client, "111", contacts=[profile(wa_id=sender, user_id=who)], messages=[message])


def drain(jobs):
    for _ in range(8):
        if jobs.queued:
            jobs.run()


def receive(client, jobs, message_id, sender):
    post(client, message_id, sender)
    drain(jobs)


def sql(tenant_id, statement):
    with tenant_session(tenant_id, "system") as context:
        result = context.db.execute(text(statement))
        found = result.scalar() if statement.lstrip().startswith("select") else None
        context.db.commit()
        return found


def status_of(tenant_id, sender):
    return sql(
        tenant_id,
        f"select c.status from conversations c join contacts p on p.id = c.contact_id where p.phone_e164 = '+{sender}'",
    )


def test_the_three_plans_are_there(plans):
    found = {
        code: (p["price_minor_units"], p["included_ai_conversations"], p["max_agents"]) for code, p in plans.items()
    }
    assert found == {"starter": (299900, 500, 1), "growth": (599900, 2000, 2), "business": (1199900, 5000, 5)}


def test_a_business_without_a_plan_has_no_limit(client, jobs, login, shop):
    receive(client, jobs, "m1", "919800000001")

    assert status_of(shop, "919800000001") == "ai_active"
    found = summary(client, login, shop)
    assert (found["status"], found["plan"], found["limit"], found["used"]) == ("none", None, None, 1)


def test_recording_a_payment_starts_the_plan_once(client, login, shop, plans):
    first = pay(client, shop, plans["starter"], months=2)
    again = pay(client, shop, plans["starter"], months=2)

    assert first.status_code == 201, first.text
    assert (again.status_code, again.json()["code"]) == (409, "already_recorded")
    found = summary(client, login, shop)
    assert (found["status"], found["plan"]["code"], found["limit"], found["warning"]) == (
        "active",
        "starter",
        500,
        "none",
    )
    assert len(found["payments"]) == 1 and found["payments"][0]["receipt_number"]
    ends = datetime.fromisoformat(found["period_end"])
    assert 55 < (ends - datetime.now(UTC)).days < 63
    assert datetime.fromisoformat(found["window_end"]) < ends
    assert sql(shop, "select count(*) from audit_logs where action = 'billing.payment_recorded'") == 1


def test_a_refund_takes_the_months_back_once(client, login, shop, plans):
    pay(client, shop, plans["starter"], "A")
    second = pay(client, shop, plans["starter"], "B").json()
    before = summary(client, login, shop)["period_end"]
    url = f"{PLATFORM}/tenants/{shop}/payments/{second['id']}/refund"

    assert client.post(url).status_code == 204
    assert client.post(url).json()["code"] == "already_refunded"
    found = summary(client, login, shop)
    assert found["period_end"] < before and found["status"] == "active"
    assert {p["status"] for p in found["payments"]} == {"paid", "refunded"}


def test_refunding_a_payment_from_an_ended_plan_leaves_the_new_one_alone(client, login, shop, plans):
    old = pay(client, shop, plans["starter"], "old").json()
    sql(shop, "update payments set paid_at = paid_at - interval '60 days'")
    sql(shop, "update subscriptions set current_period_end = now() - interval '1 day'")
    pay(client, shop, plans["starter"], "new")
    before = summary(client, login, shop)["period_end"]

    assert client.post(f"{PLATFORM}/tenants/{shop}/payments/{old['id']}/refund").status_code == 204

    assert summary(client, login, shop)["period_end"] == before


def test_one_business_never_sees_anothers_plan_or_usage(client, jobs, register, login, shop, plans):
    other = register("bina@example.com", "Bina Bakery")["tenant_id"]
    pay(client, shop, plans["starter"])
    receive(client, jobs, "m1", "919800000001")
    login("bina@example.com")

    found = client.get("/api/v1/billing").json()

    assert (found["status"], found["used"], found["payments"]) == ("none", 0, [])
    for table in ("subscriptions", "payments", "usage_periods", "counted_conversations"):
        assert sql(shop, f"select count(*) from {table}") == 1
        assert sql(other, f"select count(*) from {table}") == 0


def test_only_the_super_admin_touches_money(client, login, shop, plans):
    plan = plans["starter"]
    login(OWNER)
    attempts = [
        pay(client, shop, plan),
        client.post(f"{PLATFORM}/tenants/{shop}/subscription/cancel"),
        client.post(f"{PLATFORM}/tenants/{shop}/payments/{uuid.uuid4()}/refund"),
        client.post(f"{PLATFORM}/plans", json={"code": "sneaky", "name": "Sneaky", "price_minor_units": 1}),
        client.patch(f"{PLATFORM}/plans/{plan['id']}", json={"price_minor_units": 1}),
        client.get(f"{PLATFORM}/tenants/{shop}/billing"),
    ]

    assert [a.status_code for a in attempts] == [403] * 6
    assert client.get("/api/v1/billing").json()["status"] == "none"


def test_at_the_limit_new_chats_go_to_staff_and_counted_ones_continue(client, jobs, llm, login, shop, plans):
    pay(client, shop, small_plan(client, limit=2))
    receive(client, jobs, "m1", "919800000001")
    receive(client, jobs, "m2", "919800000002")
    calls = len(llm.requests)

    receive(client, jobs, "m3", "919800000003")

    assert len(llm.requests) == calls
    assert status_of(shop, "919800000003") == "human_required"
    assert sql(shop, "select count(*) from conversations where handoff_reason = 'plan_limit'") == 1
    assert sql(shop, "select error_code from agent_runs where status = 'skipped'") == "plan_limit"
    receive(client, jobs, "m4", "919800000001")
    assert status_of(shop, "919800000001") == "ai_active"
    found = summary(client, login, shop)
    assert (found["used"], found["limit"], found["warning"]) == (2, 2, "reached")
    assert client.get(f"{PLATFORM}/jobs/failed").json() == []


def test_the_team_is_warned_at_80_and_100_percent_once_each(client, jobs, outbox, shop, plans):
    pay(client, shop, small_plan(client, limit=5))
    subjects = lambda: [s for _, s, _ in outbox if "AI conversations" in s]  # noqa: E731
    for n in range(1, 4):
        receive(client, jobs, f"m{n}", f"91980000000{n}")
    assert subjects() == []

    receive(client, jobs, "m4", "919800000004")
    receive(client, jobs, "m4b", "919800000004")
    assert len(subjects()) == 1 and "80%" in subjects()[0]
    receive(client, jobs, "m5", "919800000005")
    receive(client, jobs, "m6", "919800000006")

    assert len(subjects()) == 2 and "used up" in subjects()[1]


@pytest.mark.parametrize("how", ["cancel", "expire"])
def test_a_cancelled_or_expired_plan_hands_new_chats_to_staff(client, jobs, login, shop, plans, how):
    pay(client, shop, plans["starter"])
    if how == "cancel":
        assert client.post(f"{PLATFORM}/tenants/{shop}/subscription/cancel").status_code == 204
    else:
        sql(shop, "update subscriptions set current_period_end = now() - interval '1 minute'")

    receive(client, jobs, "m1", "919800000001")

    assert status_of(shop, "919800000001") == "human_required"
    found = summary(client, login, shop)
    assert (found["status"], found["limit"]) == ("cancelled" if how == "cancel" else "expired", 0)
    pay(client, shop, plans["starter"], "renewal")
    assert summary(client, login, shop)["status"] == "active"


def test_each_month_starts_a_fresh_count(client, jobs, login, shop, plans):
    pay(client, shop, small_plan(client, limit=1), months=3)
    receive(client, jobs, "m1", "919800000001")
    sql(shop, "update subscriptions set current_period_start = current_period_start - interval '32 days'")

    receive(client, jobs, "m2", "919800000002")

    assert status_of(shop, "919800000002") == "ai_active"
    assert summary(client, login, shop)["used"] == 1


def test_two_chats_cannot_both_take_the_last_place(client, jobs, login, shop, plans):
    pay(client, shop, small_plan(client, limit=1))
    for n in (1, 2):
        post(client, f"m{n}", f"91980000000{n}")
    jobs.run()  # store the messages; the answers stay queued
    with tenant_session(shop, "system") as context:
        conversations = [r[0] for r in context.db.execute(text("select id from conversations"))]
    assert len(conversations) == 2
    start, results = threading.Barrier(2), []

    def claim(conversation_id):
        with tenant_session(shop, "worker") as context:
            start.wait()
            results.append(billing.claim(context, conversation_id)[0])
            context.db.commit()

    threads = [threading.Thread(target=claim, args=(c,)) for c in conversations]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(results) == ["ok", "plan_limit"]


def test_the_plan_caps_how_many_agents_there_are(client, login, shop, plans):
    pay(client, shop, plans["starter"])
    login(OWNER)

    refused = client.post("/api/v1/agents", json={"name": "Second", "system_prompt": "Hi"})

    assert (refused.status_code, refused.json()["code"]) == (409, "plan_limit")


def test_the_business_sees_usage_and_payments_only_as_owner(client, jobs, login, shop, plans):
    pay(client, shop, plans["growth"])
    receive(client, jobs, "m1", "919800000001")
    login(OWNER)

    found = client.get("/api/v1/billing").json()

    assert (found["plan"]["name"], found["used"], found["limit"]) == ("Growth", 1, 2000)
    assert found["whatsapp"] == {"received": 1, "sent": 1, "templates": 0}
    assert found["tokens"]["shared"] > 0 and found["tokens"]["own"] == 0
    assert found["payments"][0]["amount_minor_units"] == 599900
    sql(shop, "update tenant_users set role = 'manager'")
    login(OWNER)
    assert client.get("/api/v1/billing").status_code == 403


def test_the_overview_shows_plan_use_and_money_received(client, jobs, login, shop, plans):
    pay(client, shop, plans["starter"], "A")
    refunded = pay(client, shop, plans["starter"], "B").json()
    client.post(f"{PLATFORM}/tenants/{shop}/payments/{refunded['id']}/refund")
    receive(client, jobs, "m1", "919800000001")
    login(ROOT)

    found = client.get(f"{PLATFORM}/usage").json()

    row = next(t for t in found["tenants"] if t["id"] == shop)
    assert (row["plan"], row["plan_used"], row["plan_limit"], row["received_minor_units"]) == (
        "Starter",
        1,
        500,
        299900,
    )
    assert found["received_minor_units"] == 299900


def test_a_plan_can_be_changed(client, login, shop, plans):
    url = f"{PLATFORM}/plans/{plans['starter']['id']}"

    changed = client.patch(url, json={"price_minor_units": 349900, "included_ai_conversations": 600}).json()

    assert (changed["price_minor_units"], changed["included_ai_conversations"], changed["max_agents"]) == (
        349900,
        600,
        1,
    )
    assert client.patch(url, json={"active": False}).status_code == 200
    assert pay(client, shop, plans["starter"]).json()["code"] == "plan_inactive"
