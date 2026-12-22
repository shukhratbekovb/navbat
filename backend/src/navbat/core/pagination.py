"""Keyset (cursor) pagination.

Usage:
    KEYS = [SortKey(Booking.created_at, parse_datetime), SortKey(Booking.id, parse_uuid)]
    rows, next_cursor = await paginate(session, select(Booking), KEYS, limit=20, cursor=cursor)

Requirements for sort keys:
    * columns must be NOT NULL: rows with NULL in a sort key are skipped
      (in SQL `(NULL, id) > (...)` is never true);
    * the last key must be unique (usually the primary key), otherwise rows
      that share the same value can be lost on a page boundary;
    * an index on the same columns in the same order makes every page fast.
"""

import base64
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from navbat.core.errors import DomainError, ErrorCode

T = TypeVar("T")
M = TypeVar("M")

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


class Page(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None


class InvalidCursorError(DomainError):
    code = ErrorCode.INVALID_CURSOR

    def __init__(self) -> None:
        super().__init__("Cursor is invalid or expired.")


class InvalidPageSizeError(DomainError):
    code = ErrorCode.BAD_REQUEST

    def __init__(self, limit: int) -> None:
        super().__init__(
            f"limit must be between 1 and {MAX_PAGE_SIZE}, got {limit}.",
            max_limit=MAX_PAGE_SIZE,
        )


# ---------- parsers for cursor values (strict: wrong type -> invalid cursor) ----------


def parse_datetime(value: object) -> datetime:
    if not isinstance(value, str):
        raise TypeError("datetime must be a string")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    return parsed


def parse_uuid(value: object) -> UUID:
    if not isinstance(value, str):
        raise TypeError("UUID must be a string")
    return UUID(value)


def parse_int(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError("expected an integer")
    return value


@dataclass(frozen=True, slots=True)
class SortKey:
    column: InstrumentedAttribute[Any]
    parse: Callable[[object], Any]


# ---------- cursor encoding ----------


def _dump(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    return value


def encode_cursor(values: Sequence[Any]) -> str:
    raw = json.dumps([_dump(v) for v in values], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str, keys: Sequence[SortKey]) -> list[Any]:
    """Any malformed cursor -> InvalidCursorError (client error), never a 500."""
    try:
        raw = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        if not isinstance(raw, list) or len(raw) != len(keys):
            raise InvalidCursorError
        return [key.parse(value) for key, value in zip(keys, raw, strict=True)]
    except InvalidCursorError:
        raise
    except Exception:  # cursor is user input: any parse failure is the client's fault
        raise InvalidCursorError from None


# ---------- query ----------


async def paginate(
    session: AsyncSession,
    stmt: Select[M],
    keys: Sequence[SortKey],
    *,
    limit: int = DEFAULT_PAGE_SIZE,
    cursor: str | None = None,
    desc: bool = False,
) -> tuple[list[M], str | None]:
    """Return one page of rows and the cursor of the next page (None on the last page)."""
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise InvalidPageSizeError(limit)

    columns = [key.column for key in keys]

    if cursor is not None:
        after = decode_cursor(cursor, keys)
        row, bound = tuple_(*columns), tuple_(*after)
        stmt = stmt.where(row < bound if desc else row > bound)

    order = [c.desc() for c in columns] if desc else [c.asc() for c in columns]
    rows = list((await session.scalars(stmt.order_by(*order).limit(limit + 1))).all())

    if len(rows) <= limit:
        return rows, None
    rows = rows[:limit]
    last = rows[-1]
    return rows, encode_cursor([getattr(last, column.key) for column in columns])
