"""Shared pytest fixtures.

Integration fixtures start a real Postgres in Docker (testcontainers).
The container is started lazily, once per test session, and only when a test
actually requests `db_engine` / `db_session` — unit tests don't need Docker.
"""

from collections.abc import AsyncIterator, Callable, Iterator
from typing import TypeAlias

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from testcontainers.community.postgres import PostgresContainer

from navbat.core.db import dispose_engine
from navbat.core.settings import get_settings
from navbat.main import create_app

POSTGRES_IMAGE = "postgres:17-alpine"  # keep in sync with docker-compose.yml


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # pytest-alembic tests run against real Postgres: treat them as integration,
    # so `make test-unit` (-m "not integration") skips them.
    for item in items:
        if item.get_closest_marker("alembic"):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    with PostgresContainer(POSTGRES_IMAGE, driver="asyncpg") as container:
        yield container


@pytest.fixture(scope="session")
def database_url(postgres_container: PostgresContainer) -> str:
    return postgres_container.get_connection_url()


@pytest.fixture(scope="session")
async def db_engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(database_url)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Session wrapped in a transaction that is rolled back after each test.

    Even `session.commit()` inside a test only releases a SAVEPOINT,
    so every test starts with a clean database.
    """
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


# ---------- App-level fixtures ----------

SetAppEnv: TypeAlias = Callable[[str], None]


@pytest.fixture
async def set_app_env(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[SetAppEnv]:
    """Point app settings (and the lazily created engine) at a given database.

    Env vars take priority over .env files. Settings and engine caches are reset
    before and after the test, so each test gets a fresh engine.
    """

    def _set(database_url: str) -> None:
        monkeypatch.setenv("DATABASE_URL", database_url)
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        get_settings.cache_clear()

    yield _set
    await dispose_engine()
    get_settings.cache_clear()


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """HTTP client that calls the app in-process (no real server)."""
    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client
