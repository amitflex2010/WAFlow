"""Operator commands. Run with the schema owner's connection, for example:

docker compose run --rm migrate python -m app.cli create-super-admin you@example.com "Your Name"
"""

import argparse
import getpass
import json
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
from app.services import accounts, audit, tenant_data, whatsapp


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


def create_super_admin(email: str, full_name: str) -> None:
    """The first account on a new installation. The password is prompted for, never an argument."""
    password = getpass.getpass("Password for the new super admin: ")
    if not 10 <= len(password) <= 128:
        raise SystemExit("The password must be 10 to 128 characters.")
    with owner_session() as db:
        try:
            user = accounts.create_user(db, email.strip().lower(), password, full_name)
        except accounts.EmailTaken:
            raise SystemExit("That address already has an account. Use grant-platform-admin.") from None
        db.add(PlatformAdmin(user_id=user.id))
        audit.record(db, "platform.admin_granted", actor_type="system", resource_type="user", resource_id=user.id)
        db.commit()
    print("Done.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("grant-platform-admin", "revoke-platform-admin"):
        commands.add_parser(name).add_argument("email")
    creation = commands.add_parser("create-super-admin")
    creation.add_argument("email")
    creation.add_argument("name")
    connection = commands.add_parser("connect-whatsapp")
    connection.add_argument("slug")
    connection.add_argument("--waba-id", required=True)
    connection.add_argument("--phone-number-id", required=True)
    commands.add_parser("export-tenant").add_argument("slug")
    removal = commands.add_parser("delete-tenant")
    removal.add_argument("slug")
    removal.add_argument("--confirm", default="")
    args = parser.parse_args(argv)
    if args.command == "export-tenant":
        print(json.dumps(tenant_data.export(args.slug), default=str, indent=1))
        return
    if args.command == "delete-tenant":
        tenant_data.delete(args.slug, args.confirm)
        print("Deleted.")
        return
    if args.command == "create-super-admin":
        create_super_admin(args.email, args.name)
        return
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
