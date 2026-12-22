"""Keyset pagination against real Postgres."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import DateTime, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from navbat.core.pagination import (
    MAX_PAGE_SIZE,
    InvalidCursorError,
    InvalidPageSizeError,
    SortKey,
    encode_cursor,
    paginate,
    parse_datetime,
    parse_uuid,
)

pytestmark = pytest.mark.integration


class _Base(DeclarativeBase):
    pass


class Item(_Base):
    __tablename__ = "pagination_test_items"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


KEYS = [SortKey(Item.created_at, parse_datetime), SortKey(Item.id, parse_uuid)]
T0 = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
async def items(db_session: AsyncSession) -> list[Item]:
    """7 rows; groups of rows share `created_at` to test tie-breaking by id.

    Table and rows live inside the test transaction and are rolled back.
    """
    connection = await db_session.connection()
    await connection.run_sync(_Base.metadata.create_all)
    offsets = [0, 0, 0, 1, 2, 2, 3]  # days
    rows = [Item(id=uuid4(), created_at=T0 + timedelta(days=d)) for d in offsets]
    db_session.add_all(rows)
    await db_session.flush()
    return sorted(rows, key=lambda r: (r.created_at, r.id))


async def walk(session: AsyncSession, *, limit: int, desc: bool = False) -> list[list[UUID]]:
    pages: list[list[UUID]] = []
    cursor: str | None = None
    while True:
        rows, cursor = await paginate(
            session, select(Item), KEYS, limit=limit, cursor=cursor, desc=desc
        )
        pages.append([row.id for row in rows])
        if cursor is None:
            return pages


@pytest.mark.parametrize("limit", [1, 2, 3, 7, 100])
async def test_walk_ascending_returns_every_row_once_in_order(
    db_session: AsyncSession, items: list[Item], limit: int
) -> None:
    pages = await walk(db_session, limit=limit)

    assert [row_id for page in pages for row_id in page] == [item.id for item in items]
    assert all(len(page) <= limit for page in pages)


@pytest.mark.parametrize("limit", [1, 3])
async def test_walk_descending(db_session: AsyncSession, items: list[Item], limit: int) -> None:
    pages = await walk(db_session, limit=limit, desc=True)

    assert [row_id for page in pages for row_id in page] == [item.id for item in reversed(items)]


async def test_last_page_has_no_cursor_when_count_is_multiple_of_limit(
    db_session: AsyncSession, items: list[Item]
) -> None:
    rows, cursor = await paginate(db_session, select(Item), KEYS, limit=len(items))

    assert len(rows) == len(items)
    assert cursor is None


async def test_page_boundary_inside_group_of_equal_timestamps(
    db_session: AsyncSession, items: list[Item]
) -> None:
    # First 3 rows share created_at: a page of 2 ends in the middle of the group.
    first, cursor = await paginate(db_session, select(Item), KEYS, limit=2)
    second, _ = await paginate(db_session, select(Item), KEYS, limit=2, cursor=cursor)

    assert [r.id for r in first] == [items[0].id, items[1].id]
    assert second[0].id == items[2].id


async def test_cursor_respects_where_filter(db_session: AsyncSession, items: list[Item]) -> None:
    stmt = select(Item).where(Item.created_at >= T0 + timedelta(days=2))
    rows, cursor = await paginate(db_session, stmt, KEYS, limit=10)

    assert [r.id for r in rows] == [i.id for i in items if i.created_at >= T0 + timedelta(days=2)]
    assert cursor is None


async def test_empty_table(db_session: AsyncSession) -> None:
    connection = await db_session.connection()
    await connection.run_sync(_Base.metadata.create_all)

    rows, cursor = await paginate(db_session, select(Item), KEYS, limit=5)

    assert rows == []
    assert cursor is None


@pytest.mark.parametrize("limit", [0, -1, MAX_PAGE_SIZE + 1])
async def test_invalid_limit_is_rejected(
    db_session: AsyncSession, items: list[Item], limit: int
) -> None:
    with pytest.raises(InvalidPageSizeError):
        await paginate(db_session, select(Item), KEYS, limit=limit)


async def test_forged_cursor_is_rejected_before_query(
    db_session: AsyncSession, items: list[Item]
) -> None:
    forged = encode_cursor(["2026-01-01T00:00:00+00:00", 123])

    with pytest.raises(InvalidCursorError):
        await paginate(db_session, select(Item), KEYS, limit=2, cursor=forged)
