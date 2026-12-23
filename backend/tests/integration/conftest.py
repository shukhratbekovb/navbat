"""Fixtures for pytest-alembic: built-in migration tests run against test Postgres.

pytest-alembic attaches its built-in tests to this file
(see `pytest_alembic_tests_path` in pyproject.toml):
    test_single_head_revision, test_upgrade, test_model_definitions_match_ddl,
    test_up_down_consistency.
Our own stricter rollback check lives in test_migrations.py.
"""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import alembic.config
import pytest
from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture
def alembic_config() -> alembic.config.Config:
    """Our real config: alembic.ini + [tool.alembic] from pyproject.toml."""
    return alembic.config.Config(
        BACKEND_DIR / "alembic.ini",
        toml_file=BACKEND_DIR / "pyproject.toml",
        attributes={"configure_logger": False},  # keep pytest's logging intact
    )


@pytest.fixture
def alembic_engine(database_url: str) -> Iterator[AsyncEngine]:
    """Async engine on the testcontainers Postgres.

    pytest-alembic detects AsyncEngine, opens a connection itself and hands it
    to env.py via config.attributes["connection"] - env.py then uses it as is.
    NullPool: every step runs in its own asyncio.run(), connections must not
    outlive their event loop.
    """
    engine = create_async_engine(database_url, poolclass=pool.NullPool)
    asyncio.run(_reset_schema(engine))
    yield engine
    # A failed migration test may leave tables behind: never leak them
    # into the next test (or into db_session-based tests on the same DB).
    asyncio.run(_reset_schema(engine))


async def _reset_schema(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
