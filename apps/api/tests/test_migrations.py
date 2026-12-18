"""Runs against waflow_test only: it downgrades the schema to nothing."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.pool import NullPool

from app.core.config import settings


@pytest.fixture(scope="module")
def alembic_config():
    assert settings.owner_database_url and settings.owner_database_url.endswith("_test")
    return Config("alembic.ini")


@pytest.fixture
def migrated(alembic_config):
    command.upgrade(alembic_config, "head")


def engine_for(url):
    return create_engine(url, poolclass=NullPool)


def scalar(url, sql):
    with engine_for(url).connect() as connection:
        return connection.execute(text(sql)).scalar()


def test_up_down_up(alembic_config):
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    assert scalar(settings.owner_database_url, "select count(*) from alembic_version") == 0

    command.upgrade(alembic_config, "head")
    assert scalar(settings.owner_database_url, "select version_num from alembic_version") == "0001"


def test_vector_extension_is_installed(migrated):
    assert scalar(settings.database_url, "select count(*) from pg_extension where extname = 'vector'") == 1


def test_app_role_is_not_privileged(migrated):
    with engine_for(settings.database_url).connect() as connection:
        row = connection.execute(
            text("select rolname, rolsuper, rolbypassrls from pg_roles where rolname = current_user")
        ).one()

    assert tuple(row) == ("waflow_app", False, False)


def test_app_role_cannot_create_tables(migrated):
    with engine_for(settings.database_url).begin() as connection:
        with pytest.raises(ProgrammingError, match="permission denied"):
            connection.execute(text("create table intruder (id int)"))


def test_app_role_can_use_tables_the_owner_creates_later(migrated):
    owner = engine_for(settings.owner_database_url)
    with owner.begin() as connection:
        connection.execute(text("create table grant_probe (id serial primary key, note text)"))
    try:
        with engine_for(settings.database_url).begin() as connection:
            connection.execute(text("insert into grant_probe (note) values ('a')"))
            connection.execute(text("update grant_probe set note = 'b'"))
            assert connection.execute(text("select note from grant_probe")).scalar() == "b"
            connection.execute(text("delete from grant_probe"))
        with engine_for(settings.database_url).begin() as connection:
            with pytest.raises(ProgrammingError, match="must be owner"):
                connection.execute(text("drop table grant_probe"))
    finally:
        with owner.begin() as connection:
            connection.execute(text("drop table grant_probe"))
