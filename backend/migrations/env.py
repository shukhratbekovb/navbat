"""Alembic environment (async, asyncpg).

* DB URL comes from navbat settings (DATABASE_URL), never from alembic.ini.
* Models are discovered automatically: every `navbat.<module>.models`
  (module or package) is imported, so autogenerate sees all tables.
* A caller may pass `config.attributes["connection"]`: a sync Connection
  or an AsyncEngine (pytest-alembic does both). Otherwise an engine is
  created here from settings.
"""

import asyncio
import importlib
import pkgutil
from logging.config import fileConfig
from typing import Any

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

import navbat
from navbat.core.db import Base
from navbat.core.settings import get_settings

config = context.config

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def import_models() -> None:
    """Import `navbat.<module>.models` of every domain module, if present."""
    for module in pkgutil.iter_modules(navbat.__path__):
        if not module.ispkg:
            continue
        try:
            importlib.import_module(f"navbat.{module.name}.models")
        except ModuleNotFoundError as exc:
            if exc.name != f"navbat.{module.name}.models":
                raise  # a real import error inside models.py must not be hidden


import_models()
target_metadata = Base.metadata


def _configure(**kwargs: Any) -> None:
    context.configure(
        target_metadata=target_metadata,
        compare_type=True,  # detect column type changes
        compare_server_default=True,  # detect server_default changes
        **kwargs,
    )


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: render SQL without connecting."""
    _configure(
        url=str(get_settings().database_url),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    _configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)


async def run_with_own_engine() -> None:
    engine = create_async_engine(str(get_settings().database_url), poolclass=pool.NullPool)
    try:
        await run_async_migrations(engine)
    finally:
        await engine.dispose()


def run_migrations_online() -> None:
    connectable = config.attributes.get("connection")
    if connectable is None:
        asyncio.run(run_with_own_engine())
    elif isinstance(connectable, AsyncEngine):
        asyncio.run(run_async_migrations(connectable))  # caller owns and disposes the engine
    else:
        do_run_migrations(connectable)  # already a sync Connection


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
