"""Operator commands. Run with the schema owner's connection, for example:

docker compose run --rm migrate python -m app.cli grant-platform-admin you@example.com
"""

import argparse
import getpass
import os
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.context import TenantContext
from app.core.db import set_context
from app.integrations.meta_whatsapp.client import MetaError
from app.models.tables import PlatformAdmin, Tenant, User
from app.services import audit, whatsapp


@contextmanager
def owner_session() -> Iterator[Session]:
    if not settings.owner_database_url:
        raise SystemExit("OWNER_DATABASE_URL is not set.")
    with Session(create_engine(settings.owner_database_url, poolclass=NullPool)) as db:
        yield db


def connect_whatsapp(slug: str, waba_id: str, phone_number_id: str) -> None:
    """Assisted connection for pilots. The token is never an argument, so it stays out of shell history."""
    token = os.environ.get("META_ACCESS_TOKEN") or getpass.getpass("Meta access token: ")
    with owner_session() as db:
        tenant = db.scalar(
            select(Tenant).where(Tenant.slug == slug.lower(), Tenant.status.not_in(("cancelled", "deleted")))
        )
        if tenant is None:
            raise SystemExit("No business has that slug.")
        set_context(db, tenant_id=tenant.id)
        try:
            whatsapp.connect(TenantContext(db, tenant.id, "system"), waba_id, phone_number_id, token.strip())
        except whatsapp.NumberInUse:
            raise SystemExit("That number is connected to another business.") from None
        except MetaError as error:
            raise SystemExit(f"Meta did not accept it: {error}.") from None
    print("Connected.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("grant-platform-admin", "revoke-platform-admin"):
        commands.add_parser(name).add_argument("email")
    connection = commands.add_parser("connect-whatsapp")
    connection.add_argument("slug")
    connection.add_argument("--waba-id", required=True)
    connection.add_argument("--phone-number-id", required=True)
    args = parser.parse_args(argv)
    if args.command == "connect-whatsapp":
        connect_whatsapp(args.slug, args.waba_id, args.phone_number_id)
        return
    grant = args.command == "grant-platform-admin"

    with owner_session() as db:
        user = db.scalar(select(User).where(User.email == args.email.strip().lower()))
        if user is None:
            raise SystemExit("No account has that email address.")
        existing = db.get(PlatformAdmin, user.id)
        if grant and existing is None:
            db.add(PlatformAdmin(user_id=user.id))
        elif not grant and existing is not None:
            db.delete(existing)
        action = "platform.admin_granted" if grant else "platform.admin_revoked"
        audit.record(db, action, actor_type="system", resource_type="user", resource_id=user.id)
        db.commit()
    print("Done.")


if __name__ == "__main__":
    main()
