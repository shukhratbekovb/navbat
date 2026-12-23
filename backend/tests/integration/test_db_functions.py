"""Behaviour of DB objects created by migrations (extensions, SQL functions)."""

import asyncio
from collections.abc import Sequence
from datetime import time
from typing import Any

import pytest
from pytest_alembic import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

pytestmark = pytest.mark.integration


def query(engine: AsyncEngine, sql: str, **params: Any) -> Sequence[Any]:
    async def run() -> Sequence[Any]:
        async with engine.connect() as connection:
            result = await connection.execute(text(sql), params)
            return result.all()

    return asyncio.run(run())


@pytest.fixture
def migrated(alembic_runner: MigrationContext, alembic_engine: AsyncEngine) -> AsyncEngine:
    alembic_runner.migrate_up_to("heads")
    return alembic_engine


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("00:00", 0),
        ("00:01", 1),
        ("09:30", 570),
        ("12:00", 720),
        ("23:59", 1439),
        ("23:59:59.999999", 1439),  # seconds are dropped, never rounds up to 1440
        ("09:30:45", 570),
    ],
)
def test_minute_of_day(migrated: AsyncEngine, value: str, expected: int) -> None:
    rows = query(migrated, "SELECT minute_of_day(:t)", t=time.fromisoformat(value))

    assert rows[0][0] == expected


def test_minute_of_day_null(migrated: AsyncEngine) -> None:
    assert query(migrated, "SELECT minute_of_day(NULL::time)")[0][0] is None


def test_minute_of_day_is_immutable_and_parallel_safe(migrated: AsyncEngine) -> None:
    rows = query(
        migrated,
        "SELECT provolatile::text, proparallel::text FROM pg_proc WHERE proname = 'minute_of_day'",
    )

    assert rows == [("i", "s")]  # i = IMMUTABLE, s = PARALLEL SAFE


def test_minute_of_day_usable_in_index(migrated: AsyncEngine) -> None:
    """Only IMMUTABLE functions are allowed in index expressions."""

    async def run() -> None:
        async with migrated.begin() as connection:
            await connection.execute(text("CREATE TEMP TABLE slots (starts time NOT NULL)"))
            await connection.execute(text("CREATE INDEX ON slots (minute_of_day(starts))"))

    asyncio.run(run())


def test_btree_gist_allows_exclusion_with_scalar_and_range(migrated: AsyncEngine) -> None:
    """Same resource + overlapping time range is rejected: needs btree_gist for `=`."""

    async def run() -> None:
        async with migrated.connect() as connection:
            await connection.execute(
                text(
                    """
                    CREATE TEMP TABLE bookings (
                        resource_id int NOT NULL,
                        during int4range NOT NULL,
                        EXCLUDE USING gist (resource_id WITH =, during WITH &&)
                    )
                    """
                )
            )
            insert = text("INSERT INTO bookings VALUES (:r, int4range(:a, :b))")
            await connection.execute(insert, {"r": 1, "a": 540, "b": 600})  # 09:00-10:00
            await connection.execute(insert, {"r": 2, "a": 540, "b": 600})  # other resource
            await connection.execute(insert, {"r": 1, "a": 600, "b": 660})  # touching, ok
            with pytest.raises(IntegrityError):
                await connection.execute(insert, {"r": 1, "a": 570, "b": 630})  # overlaps

    asyncio.run(run())
