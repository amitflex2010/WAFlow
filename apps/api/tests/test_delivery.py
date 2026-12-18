import itertools

import pytest
from inbound_helpers import post_webhook
from sqlalchemy import text

from app.core.context import tenant_session
from app.services import delivery, whatsapp


@pytest.fixture
def tenant(two_tenants, meta):
    with tenant_session(two_tenants["a"][0], "system") as context:
        whatsapp.connect(context, "900", "111", "t")
    return two_tenants["a"][0]


def sql(tenant_id, statement):
    with tenant_session(tenant_id, "system") as context:
        result = context.db.execute(text(statement))
        rows = [] if statement.startswith("insert") else result.all()
        context.db.commit()
        return rows


def add_sent(tenant_id, wamid="wamid.1"):
    sql(tenant_id, "insert into contacts (tenant_id, phone_e164) values (current_setting('app.tenant_id')::uuid, '+1')")
    sql(tenant_id, "insert into conversations (tenant_id, contact_id) select tenant_id, id from contacts")
    sql(
        tenant_id,
        "insert into messages (tenant_id, conversation_id, direction, message_type, source, provider_status,"
        f" provider_message_id) select tenant_id, id, 'outbound', 'text', 'human', 'accepted', '{wamid}'"
        " from conversations",
    )


def statuses(client, jobs, *values, wamid="wamid.1"):
    for value in values:
        status = {"id": wamid, "status": value, "timestamp": "1800000000"}
        if value == "failed":
            status["errors"] = [{"code": 131026}]
        post_webhook(client, "111", statuses=[status])
    jobs.run()


def state(tenant_id):
    return tuple(sql(tenant_id, "select provider_status, error_code from messages")[0])


@pytest.mark.parametrize("order", list(itertools.permutations(["sent", "delivered", "read"])))
def test_statuses_only_move_forward(client, jobs, tenant, order):
    add_sent(tenant)

    statuses(client, jobs, *order)

    assert state(tenant) == ("read", None)
    assert len(sql(tenant, "select * from message_delivery_events")) == 3


@pytest.mark.parametrize(
    "order, expected",
    [
        (["sent", "failed"], ("failed", "131026")),
        (["failed", "sent"], ("failed", "131026")),
        (["delivered", "failed"], ("delivered", None)),
        (["failed", "delivered"], ("delivered", None)),
        (["played"], ("read", None)),
        (["mystery"], ("accepted", None)),
    ],
)
def test_failed_and_unusual_statuses(client, jobs, tenant, order, expected):
    add_sent(tenant)

    statuses(client, jobs, *order)

    assert state(tenant) == expected


def test_a_status_that_beats_the_send_record_is_applied_later(client, jobs, tenant):
    statuses(client, jobs, "delivered")
    add_sent(tenant)

    with tenant_session(tenant, "system") as context:
        message = context.db.execute(text("select id from messages")).scalar_one()
        from app.models.tables import Message

        row = context.db.get(Message, message)
        assert row
        delivery.apply_stored(context, row)
        context.db.commit()

    assert state(tenant) == ("delivered", None)
    assert sql(tenant, "select message_id from message_delivery_events")[0][0] is not None
