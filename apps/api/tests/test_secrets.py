import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.context import tenant_session
from app.integrations import secrets


def test_a_secret_is_stored_encrypted_and_read_back_by_its_tenant_only(two_tenants):
    a, b = two_tenants["a"][0], two_tenants["b"][0]
    with tenant_session(a, "system") as context:
        ref = secrets.store(context, "EAAG-token")
        context.db.commit()
        assert secrets.read(context, ref) == "EAAG-token"
        assert "EAAG-token" not in context.db.execute(text("select ciphertext from secrets")).scalar_one()

    with tenant_session(b, "system") as context:
        with pytest.raises(secrets.SecretUnavailable):
            secrets.read(context, ref)


def test_a_deleted_secret_is_gone(two_tenants):
    with tenant_session(two_tenants["a"][0], "system") as context:
        ref = secrets.store(context, "x")
        secrets.delete(context, ref)

        with pytest.raises(secrets.SecretUnavailable):
            secrets.read(context, ref)


def test_without_a_key_nothing_is_stored(two_tenants, monkeypatch):
    monkeypatch.setattr(settings, "encryption_key", "")
    with tenant_session(two_tenants["a"][0], "system") as context:
        with pytest.raises(secrets.SecretUnavailable):
            secrets.store(context, "x")
