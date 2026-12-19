import json
import re
import uuid
import zlib

import httpx
import pytest
import redis
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.core.config import settings

TABLES = ", ".join(
    [
        "llm_usage",
        "conversation_notes",
        "document_chunks",
        "documents",
        "tenant_model_keys",
        "agent_runs",
        "agent_prompt_versions",
        "agents",
        "message_delivery_events",
        "messages",
        "conversations",
        "contacts",
        "webhook_events",
        "whatsapp_accounts",
        "secrets",
        "audit_logs",
        "email_tokens",
        "auth_sessions",
        "platform_admins",
        "tenant_settings",
        "tenant_users",
        "users",
        "tenants",
        "subscriptions",
        "payments",
        "usage_periods",
        "counted_conversations",
        "eval_cases",
        "eval_runs",
        "eval_results",
    ]
)


@pytest.fixture(scope="session")
def alembic_config():
    # The tests downgrade and truncate, so never anywhere but a test database.
    assert settings.owner_database_url and settings.owner_database_url.endswith("_test")
    return Config("alembic.ini")


@pytest.fixture
def migrated(alembic_config):
    command.upgrade(alembic_config, "head")


@pytest.fixture(scope="session")
def owner_engine():
    engine = create_engine(settings.owner_database_url)  # type: ignore[arg-type]
    yield engine
    engine.dispose()


@pytest.fixture
def clean(migrated, owner_engine):
    with owner_engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {TABLES}"))
        # Plans are seeded by the migration: tests may add or edit them, so put those back.
        connection.execute(text("DELETE FROM subscription_plans WHERE code NOT IN ('starter', 'growth', 'business')"))
        connection.execute(
            text("UPDATE subscription_plans SET price_minor_units = 299900, active = true WHERE code = 'starter'")
        )
        connection.execute(
            text(
                "UPDATE subscription_plans SET entitlements = jsonb_build_object("
                "'included_ai_conversations', 500, 'max_agents', 1) WHERE code = 'starter'"
            )
        )
    redis.Redis.from_url(settings.redis_url).flushdb()


@pytest.fixture
def two_tenants(clean):
    """Tenants A and B, each with an owner, a setting and an audit row."""
    from app.core.db import SessionLocal, set_context
    from app.models.tables import AuditLog, Tenant, TenantSetting, TenantUser, User

    ids = {}
    for name in ("a", "b"):
        tenant_id, user_id = uuid.uuid4(), uuid.uuid4()
        with SessionLocal() as db, db.begin():
            db.add(Tenant(id=tenant_id, name=name, slug=name, industry="salon"))
            db.add(User(id=user_id, email=f"{name}@example.com", password_hash="x", full_name=name))
            db.flush()
            set_context(db, tenant_id=tenant_id)
            db.add(TenantUser(tenant_id=tenant_id, user_id=user_id, role="owner"))
            db.add(TenantSetting(tenant_id=tenant_id, setting_key="greeting", setting_value=name))
            db.add(AuditLog(tenant_id=tenant_id, actor_type="user", actor_id=user_id, action="seed"))
        ids[name] = (tenant_id, user_id)
    return ids


@pytest.fixture
def client(clean):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """Keep mail in a list instead of sending it."""
    from app.services import email

    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(email, "deliver", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


PASSWORD = "correct horse battery"


def add_tenant(email="asha@example.com", business="Asha Salon", password=PASSWORD):
    """A business with its owner, as the super admin would make it."""
    from app.core.db import SessionLocal
    from app.services import accounts

    with SessionLocal() as db:
        user = accounts.create_user(db, email, password, "Asha")
        tenant = accounts.create_tenant(db, user.id, business)
        db.commit()
        return {"user_id": str(user.id), "tenant_id": str(tenant.id)}


@pytest.fixture
def register(client):
    """Make a business without signing in, so each test chooses who is signed in."""
    return add_tenant


@pytest.fixture
def login(client):
    def _login(email="asha@example.com", password=PASSWORD):
        client.cookies.clear()
        response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert response.status_code == 204, response.text

    return _login


class FakeMeta:
    """Stands in for Meta's API: records requests and answers as told."""

    def __init__(self):
        self.requests = []
        self.error = None  # (http status, Meta error code)

    def handle(self, request):
        self.requests.append(request)
        if self.error:
            status, code = self.error
            return httpx.Response(status, json={"error": {"code": code, "message": "no"}})
        if request.method == "GET":
            number = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(
                200,
                json={
                    "id": number,
                    "display_phone_number": "+1 555 0100",
                    "verified_name": "Asha Salon",
                    "quality_rating": "GREEN",
                },
            )
        if request.url.path.endswith("/subscribed_apps"):
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"messages": [{"id": f"wamid.{len(self.requests)}"}]})


@pytest.fixture
def meta(monkeypatch):
    from app.integrations.meta_whatsapp import client as meta_client

    fake = FakeMeta()
    monkeypatch.setattr(meta_client, "default_transport", httpx.MockTransport(fake.handle))
    return fake


@pytest.fixture(autouse=True)
def uploads(monkeypatch, tmp_path):
    """Uploaded files go to a folder of the test's own."""
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "uploads"))


@pytest.fixture(scope="session", autouse=True)
def cheap_password_hashing():
    """Hashing is deliberately slow; tests register dozens of people."""
    from argon2 import PasswordHasher

    from app.core import security

    real = security._hasher
    security._hasher = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
    yield
    security._hasher = real


class Jobs:
    """Stands in for the broker: keeps what was queued until the test runs it."""

    def __init__(self):
        self.queued: list[tuple[str, tuple]] = []
        self.broken = False

    def publish(self, name, *ids, countdown=0):
        if not self.broken:
            self.queued.append((name, ids))
        return not self.broken

    def run(self):
        """Run everything queued, including what those jobs queue, except delayed retries."""
        from app.workers import tasks
        from app.workers.celery_app import celery_app

        assert tasks
        batch, self.queued = self.queued, []
        for name, ids in batch:
            celery_app.tasks[name].run(*(str(i) for i in ids))


@pytest.fixture(autouse=True)
def jobs(monkeypatch):
    from app.workers import queue

    fake = Jobs()
    monkeypatch.setattr(queue, "publish", fake.publish)
    return fake


class FakeLLM:
    """Stands in for OpenAI: records requests and answers with the queued decision or error."""

    def __init__(self):
        self.requests: list[dict] = []
        self.embedded: list[dict] = []  # embedding requests
        self.keys: list[str] = []  # the key each call was made with
        self.key_errors: dict[str, tuple[int, str]] = {}
        self.embed_error = None
        self.decision = {"intent": "faq", "action": "reply", "reply_text": "We open at 10.", "handoff_reason": None}
        self.error = None  # (http status, error code) or an exception
        self.verdict = {"verdict": "supported", "reason": "It is in the text."}  # what the grader answers
        self.during_call = None  # something to happen while the model is "thinking"

    def handle(self, request):
        key = request.headers["authorization"].removeprefix("Bearer ")
        self.keys.append(key)
        if key in self.key_errors:
            status, code = self.key_errors[key]
            return httpx.Response(status, json={"error": {"code": code, "type": code}})
        if request.url.path.endswith("/embeddings"):
            return self.embed(json.loads(request.content))
        self.requests.append(json.loads(request.content))
        if self.during_call:
            action, self.during_call = self.during_call, None
            action()
        if isinstance(self.error, Exception):
            raise self.error
        if self.error:
            status, code = self.error
            return httpx.Response(status, json={"error": {"code": code, "type": code, "message": "secret detail"}})
        asked = self.requests[-1].get("response_format", {}).get("json_schema", {}).get("name")
        answer = self.verdict if asked == "verdict" else self.decision
        return httpx.Response(
            200,
            json={
                "model": "test-model-1",
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            },
        )

    def embed(self, body):
        self.embedded.append(body)
        if self.embed_error:
            status, code = self.embed_error
            return httpx.Response(status, json={"error": {"code": code, "type": code}})
        data = [{"index": i, "embedding": words(text, body["dimensions"])} for i, text in enumerate(body["input"])]
        usage = {"prompt_tokens": 5 * len(data), "total_tokens": 5 * len(data)}
        return httpx.Response(200, json={"model": body["model"], "data": data, "usage": usage})


def words(text, size):
    """A stand-in embedding: texts that share words point the same way."""
    vector = [0.0] * size
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        vector[zlib.crc32(word.encode()) % size] += 1.0
    length = sum(v * v for v in vector) ** 0.5
    return [v / length for v in vector] if length else [1.0] + [0.0] * (size - 1)


@pytest.fixture(autouse=True)
def llm(monkeypatch):
    """Autouse so that no test can reach a real model."""
    from app.integrations.llm import openai

    fake = FakeLLM()
    monkeypatch.setattr(openai, "default_transport", httpx.MockTransport(fake.handle))
    return fake
