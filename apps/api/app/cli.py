"""Operator commands. Run with the schema owner's connection, for example:

docker compose run --rm migrate python -m app.cli grant-platform-admin you@example.com
"""

import argparse
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.models.tables import PlatformAdmin, User
from app.services import audit


@contextmanager
def owner_session() -> Iterator[Session]:
    if not settings.owner_database_url:
        raise SystemExit("OWNER_DATABASE_URL is not set.")
    with Session(create_engine(settings.owner_database_url, poolclass=NullPool)) as db:
        yield db


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    parser.add_argument("command", choices=["grant-platform-admin", "revoke-platform-admin"])
    parser.add_argument("email")
    args = parser.parse_args(argv)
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
