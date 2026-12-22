from datetime import UTC, datetime, timedelta, timezone

import pytest

from navbat.core.clock import Clock, FixedClock, SystemClock, get_clock


def test_system_clock_returns_aware_utc_now() -> None:
    before = datetime.now(UTC)
    now = SystemClock().now()
    after = datetime.now(UTC)

    assert now.tzinfo is UTC
    assert before <= now <= after


def test_get_clock_returns_system_clock_singleton() -> None:
    assert isinstance(get_clock(), SystemClock)
    assert get_clock() is get_clock()


def test_fixed_clock_returns_fixed_time() -> None:
    moment = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
    clock = FixedClock(moment)

    assert clock.now() == moment
    assert clock.now() == moment  # does not move by itself


def test_fixed_clock_advance() -> None:
    clock = FixedClock(datetime(2026, 3, 1, 9, 0, tzinfo=UTC))

    clock.advance(timedelta(minutes=30))

    assert clock.now() == datetime(2026, 3, 1, 9, 30, tzinfo=UTC)


def test_fixed_clock_normalizes_to_utc() -> None:
    tashkent = timezone(timedelta(hours=5))
    clock = FixedClock(datetime(2026, 3, 1, 14, 0, tzinfo=tashkent))

    assert clock.now() == datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
    assert clock.now().tzinfo is UTC


def test_fixed_clock_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FixedClock(datetime(2026, 3, 1, 9, 0))


def test_implementations_satisfy_protocol() -> None:
    clocks: list[Clock] = [SystemClock(), FixedClock(datetime(2026, 1, 1, tzinfo=UTC))]
    assert all(isinstance(c.now(), datetime) for c in clocks)
