from inbound_helpers import post_webhook, text_message
from sqlalchemy import text

from app import cli
from app.core.context import tenant_session
from app.services import outbound, whatsapp
from app.workers import tasks
from app.workers.celery_app import celery_app


def connect(two_tenants, name, number):
    tenant_id = two_tenants[name][0]
    with tenant_session(tenant_id, "system") as context:
        return tenant_id, whatsapp.connect(context, "900", number, "t").id


def age(tenant_id):
    with tenant_session(tenant_id, "system") as context:
        context.db.execute(text("update webhook_events set received_at = now() - interval '5 minutes'"))
        context.db.execute(text("update messages set updated_at = now() - interval '5 minutes'"))
        context.db.commit()


def test_work_lost_while_the_broker_was_down_is_queued_again(client, two_tenants, meta, jobs):
    a, b = connect(two_tenants, "a", "111"), connect(two_tenants, "b", "222")
    jobs.broken = True
    post_webhook(client, "111", messages=[text_message("m1")])
    with tenant_session(b[0], "system") as context:
        outbound.queue_message(context, b[1], "+919800000002", "Hi", None)
    jobs.broken = False

    tasks.sweep()
    assert jobs.queued == []  # too fresh: its own job may still be on the way

    age(a[0])
    age(b[0])
    tasks.sweep()

    assert sorted(name for name, _ in jobs.queued) == ["inbound.process_event", "outbound.deliver"]
    jobs.run()
    for tenant_id, status in ((a[0], None), (b[0], "accepted")):
        with tenant_session(tenant_id, "system") as context:
            assert context.db.execute(text("select provider_status from messages")).scalar_one() == status


def test_the_worker_is_set_up_to_lose_nothing(jobs):
    conf = celery_app.conf
    assert (conf.task_acks_late, conf.task_reject_on_worker_lost, conf.worker_prefetch_multiplier) == (True, True, 1)
    assert conf.task_routes["inbound.*"] != conf.task_routes["outbound.*"]
    assert any(entry["task"] == "system.sweep" for entry in conf.beat_schedule.values())


def test_queue_metrics_are_for_platform_admins(client, register, login, meta, jobs, two_tenants):
    connect(two_tenants, "a", "111")
    post_webhook(client, "111", messages=[text_message("m1")])
    register()
    login()
    assert client.get("/api/v1/platform/queue").status_code == 403

    cli.main(["grant-platform-admin", "asha@example.com"])
    response = client.get("/api/v1/platform/queue")

    assert response.json() == {"events": {"received": 1}, "outbound": {}, "runs": {}}
