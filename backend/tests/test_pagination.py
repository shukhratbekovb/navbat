"""Cursor encoding/decoding: no database needed."""

import base64
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from navbat.api.problems import HTTP_STATUS_BY_CODE
from navbat.core.errors import ErrorCode
from navbat.core.pagination import (
    InvalidCursorError,
    SortKey,
    decode_cursor,
    encode_cursor,
    parse_datetime,
    parse_int,
    parse_uuid,
)


class _Base(DeclarativeBase):
    pass


class _Row(_Base):
    __tablename__ = "cursor_unit_rows"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


KEYS = [SortKey(_Row.created_at, parse_datetime), SortKey(_Row.id, parse_uuid)]
MOMENT = datetime(2026, 1, 1, 12, 30, 15, 123456, tzinfo=UTC)
ROW_ID = uuid4()


def _raw_cursor(payload: str) -> str:
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def test_cursor_round_trip() -> None:
    cursor = encode_cursor([MOMENT, ROW_ID])

    assert decode_cursor(cursor, KEYS) == [MOMENT, ROW_ID]


def test_cursor_is_url_safe() -> None:
    cursor = encode_cursor([MOMENT, ROW_ID])

    assert "=" not in cursor
    assert set(cursor) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")


@pytest.mark.parametrize(
    "cursor",
    [
        pytest.param("!!!", id="not-base64"),
        pytest.param(_raw_cursor("not json"), id="not-json"),
        pytest.param(_raw_cursor('{"a": 1}'), id="not-a-list"),
        pytest.param(_raw_cursor('["2026-01-01T00:00:00+00:00"]'), id="too-few-values"),
        pytest.param(encode_cursor([MOMENT, ROW_ID, 1]), id="too-many-values"),
        pytest.param(encode_cursor([MOMENT, 123]), id="uuid-as-number"),
        pytest.param(encode_cursor([MOMENT, "not-a-uuid"]), id="bad-uuid"),
        pytest.param(encode_cursor([5, ROW_ID]), id="datetime-as-number"),
        pytest.param(encode_cursor(["yesterday", ROW_ID]), id="bad-datetime"),
        pytest.param(encode_cursor(["2026-01-01T00:00:00", ROW_ID]), id="naive-datetime"),
        pytest.param(_raw_cursor("\xff\xfe"), id="not-utf8"),
        pytest.param("", id="empty"),
    ],
)
def test_malformed_cursor_raises_invalid_cursor(cursor: str) -> None:
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor, KEYS)


def test_invalid_cursor_is_client_error_400() -> None:
    error = InvalidCursorError()

    assert error.code is ErrorCode.INVALID_CURSOR
    assert HTTP_STATUS_BY_CODE[error.code] == 400
    assert error.detail


@pytest.mark.parametrize("value", [1, 0, -5])
def test_parse_int_accepts_ints(value: int) -> None:
    assert parse_int(value) == value


@pytest.mark.parametrize("value", ["1", 1.5, True, None])
def test_parse_int_rejects_other_types(value: Any) -> None:
    with pytest.raises(TypeError):
        parse_int(value)
