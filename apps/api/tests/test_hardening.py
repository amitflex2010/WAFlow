import json
import re
import time
import uuid
from typing import Any

import pytest
from agent_helpers import make_agent
from inbound_helpers import post_webhook, text_message
from sqlalchemy import text

from app import cli
from app.core.config import Settings, production_problems
from app.core.context import tenant_session
from app.main import app
from app.services import alerts, email, retention, whatsapp

# email_tokens is read by the token's hash before any tenant is known; tenant queries filter it in code.
GLOBAL = {"subscription_plans", "email_tokens"}

# The `outbox` fixture replaces this; one test needs the real one.
real_deliver = email.deliver


def scalar(owner_engine, statement):
    with owner_engine.connect() as connection:
        return connection.execute(text(statement)).scalar()


def seen_by(tenant_id, table):
    """Counted as the business itself: the owner cannot read most tables."""
    with tenant_session(tenant_id, "system") as context:
        where = "id" if table == "tenants" else "tenant_id"
        return context.db.execute(text(f"select count(*) from {table} where {where} = :t"), {"t": tenant_id}).scalar()


def run_sql(tenant_id, statement):
    with tenant_session(tenant_id, "system") as context:
        context.db.execute(text(statement))
        context.db.commit()


@pytest.fixture
def shop(client, register, meta, jobs):
    tenant_id = register()["tenant_id"]
    with tenant_session(tenant_id, "system") as context:
        whatsapp.connect(context, "900", "111", "t")
    return tenant_id


def receive(client, jobs, message_id, phone_number_id="111"):
    message = text_message(message_id, "a private question", at=int(time.time()))
    post_webhook(client, phone_number_id, messages=[message])
    for _ in range(5):
        if jobs.queued:
            jobs.run()


def test_old_messages_and_event_contents_are_removed_and_new_ones_kept(client, jobs, shop, owner_engine):
    make_agent(shop)
    receive(client, jobs, "old")
    receive(client, jobs, "new")
    receive(client, jobs, "nobody", phone_number_id="999")  # no business owns this number
    run_sql(shop, "update messages set created_at = now() - interval '400 days' where provider_message_id = 'old'")
    with owner_engine.begin() as connection:
        connection.execute(text("update webhook_events set received_at = now() - interval '31 days'"))

    retention.purge()
    retention.purge()

    assert scalar(owner_engine, "select count(*) from messages where provider_message_id = 'old'") == 0
    assert scalar(owner_engine, "select count(*) from messages where provider_message_id = 'new'") == 1
    assert scalar(owner_engine, "select count(*) from webhook_events where payload <> '{}'::jsonb") == 0
    assert scalar(owner_engine, "select count(*) from webhook_events") > 0
    assert seen_by(shop, "contacts") == 1
    with owner_engine.begin() as connection:
        connection.execute(text("update webhook_events set received_at = now() - interval '400 days'"))
    retention.purge()
    assert scalar(owner_engine, "select count(*) from webhook_events") == 0


def test_every_tenant_table_is_locked_to_its_tenant(clean, owner_engine):
    with owner_engine.connect() as connection:
        rows = connection.execute(
            text(
                "select c.relname, c.relrowsecurity, c.relforcerowsecurity,"
                " exists(select 1 from pg_policy p where p.polrelid = c.oid)"
                " from pg_class c join pg_namespace n on n.oid = c.relnamespace"
                " join pg_attribute a on a.attrelid = c.oid and a.attname = 'tenant_id' and not a.attisdropped"
                " where n.nspname = 'public' and c.relkind = 'r'"
            )
        ).all()
    checked = [r for r in rows if r.relname not in GLOBAL]
    assert len(checked) > 20
    unprotected = [r.relname for r in checked if not (r[1] and r[2] and r[3])]
    assert unprotected == []


def platform_routes():
    """From the published description, so a new route is covered without being listed here."""
    for path, operations in app.openapi()["paths"].items():
        if path.startswith("/api/v1/platform"):
            for method in operations:
                yield method.upper(), re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)


def test_no_platform_route_opens_to_a_business_owner(client, register, login):
    register()
    login()
    routes = list(platform_routes())
    assert len(routes) > 20

    answered = {(m, p): client.request(m, p, json={}).status_code for m, p in routes}

    # 422 would mean the body was read before the caller was checked; it still reaches nothing.
    assert {key: code for key, code in answered.items() if code not in (403, 422)} == {}
    client.cookies.clear()
    assert {client.request(m, p, json={}).status_code for m, p in routes} <= {401, 422}


def test_responses_carry_security_headers(client):
    headers = client.get("/api/v1/auth/me").headers

    assert headers["x-content-type-options"] == "nosniff" and headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer" and headers["cache-control"] == "no-store"


GOOD: dict[str, Any] = {
    "database_url": "postgresql://x",
    "redis_url": "redis://x",
    "environment": "production",
    "encryption_key": "a-long-random-production-key-0123456789",
    "cookie_secure": True,
    "allowed_origins": "https://app.shop.example",
    "app_url": "https://app.shop.example",
    "mail_from": "WAFlow <no-reply@shop.example>",
}


@pytest.mark.parametrize(
    "change",
    [
        {"encryption_key": ""},
        {"encryption_key": "replace_for_local_only"},
        {"cookie_secure": False},
        {"allowed_origins": "http://localhost:5200"},
        {"app_url": "http://localhost:5200"},
        {"mail_from": "WAFlow AI <no-reply@waflow.local>"},
    ],
)
def test_production_refuses_development_settings(change):
    assert production_problems(Settings(**GOOD)) == []
    assert len(production_problems(Settings(**(GOOD | change)))) == 1
    assert production_problems(Settings(**(GOOD | change | {"environment": "development"}))) == []


def test_super_admins_are_told_once_when_work_piles_up_and_once_when_it_clears(
    client, register, jobs, shop, outbox, owner_engine, monkeypatch
):
    register("root@example.com", "Platform")
    cli.main(["grant-platform-admin", "root@example.com"])
    monkeypatch.setattr(alerts, "queue_lengths", dict)
    post_webhook(client, "111", messages=[text_message("stuck", "a private question")])
    with owner_engine.begin() as connection:
        connection.execute(text("update webhook_events set received_at = now() - interval '20 minutes'"))
    outbox.clear()

    alerts.check()
    alerts.check()

    assert [to for to, _, _ in outbox] == ["root@example.com"]
    assert "waiting" in outbox[0][1].lower() and "private question" not in outbox[0][2]
    run_sql(shop, "update webhook_events set processing_status = 'processed'")
    alerts.check()
    alerts.check()
    assert len(outbox) == 2 and "cleared" in outbox[1][1].lower()


def test_a_burst_of_failures_is_reported_with_counts_only(client, register, shop, outbox, monkeypatch):
    register("root@example.com", "Platform")
    cli.main(["grant-platform-admin", "root@example.com"])
    monkeypatch.setattr(alerts, "queue_lengths", dict)
    for _ in range(alerts.FAILURES):
        run_sql(
            shop,
            "insert into webhook_events (tenant_id, event_type, payload, processing_status, error_code)"
            f" values ('{shop}', 'message', '{{}}', 'failed', 'boom')",
        )
    outbox.clear()

    alerts.check()

    assert len(outbox) == 1 and str(alerts.FAILURES) in outbox[0][2] and "Asha" not in outbox[0][2]


def test_job_health_fails_when_the_worker_has_not_been_heard_from(client):
    assert client.get("/health/jobs").status_code == 503
    alerts.beat()
    assert client.get("/health/jobs").json() == {"status": "ok"}


def test_mail_signs_in_when_the_server_needs_it(monkeypatch):
    seen: list = []

    class Server:
        def __init__(self, *args, **kwargs): ...
        def __enter__(self):
            return self

        def __exit__(self, *args): ...
        def starttls(self, context=None):
            seen.append("tls")

        def login(self, user, password):
            seen.append(("login", user, password))

        def send_message(self, message):
            seen.append("sent")

    monkeypatch.setattr(email.smtplib, "SMTP", Server)
    monkeypatch.setattr(email.settings, "smtp_starttls", True)
    monkeypatch.setattr(email.settings, "smtp_username", "mailer")
    monkeypatch.setattr(email.settings, "smtp_password", "secret")

    real_deliver("a@example.com", "s", "b")

    assert seen == ["tls", ("login", "mailer", "secret"), "sent"]


def test_a_business_can_be_exported_without_secrets_and_deleted_when_cancelled(
    client, jobs, shop, owner_engine, capsys
):
    receive(client, jobs, "m1")
    slug = scalar(owner_engine, "select slug from tenants limit 1")

    assert all(seen_by(shop, table) for table in ("tenants", "messages", "contacts", "secrets"))
    capsys.readouterr()
    cli.main(["export-tenant", slug])
    exported = json.loads(capsys.readouterr().out)

    assert exported["messages"][0]["text_body"] == "a private question"
    assert "secrets" not in exported and "access_token_secret_ref" not in json.dumps(exported)
    with pytest.raises(SystemExit):
        cli.main(["delete-tenant", slug, "--confirm", slug])  # still active
    with owner_engine.begin() as connection:
        connection.execute(text("update tenants set status = 'cancelled'"))
    with pytest.raises(SystemExit):
        cli.main(["delete-tenant", slug, "--confirm", "wrong"])
    cli.main(["delete-tenant", slug, "--confirm", slug])

    for table in ("tenants", "messages", "contacts", "secrets", "whatsapp_accounts"):
        assert seen_by(shop, table) == 0, table
    assert scalar(owner_engine, "select count(*) from audit_logs where action = 'platform.tenant_deleted'") == 1
