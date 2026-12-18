import uuid
from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

# hide_parameters keeps customer data and password hashes out of error logs.
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    hide_parameters=True,
    connect_args={"connect_timeout": 3},
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)

_SETTINGS = {"tenant_id": "app.tenant_id", "user_id": "app.user_id"}


def _apply(connection: Connection, values: dict[str, str]) -> None:
    for key, value in values.items():
        connection.execute(text("select set_config(:name, :value, true)"), {"name": _SETTINGS[key], "value": value})


@event.listens_for(Session, "after_begin")
def _reapply_context(session: Session, transaction: object, connection: Connection) -> None:
    """A commit ends the transaction and with it the setting: start each new one scoped the same way."""
    _apply(connection, session.info.get("rls", {}))


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


def set_context(db: Session, *, tenant_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None) -> None:
    """Tell row-level security who is asking, for this transaction and the ones after it in this session."""
    values = {k: str(v) for k, v in (("tenant_id", tenant_id), ("user_id", user_id)) if v is not None}
    db.info.setdefault("rls", {}).update(values)
    _apply(db.connection(), values)
