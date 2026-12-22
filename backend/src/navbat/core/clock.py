"""Time source. Code never calls `datetime.now()` directly: it receives a `Clock`.

    def book(slot: Slot, clock: Clock) -> Booking:
        if slot.starts_at <= clock.now(): ...

Production uses `SystemClock`; tests pass a `FixedClock` and move time by hand.
In FastAPI: `clock: Clock = Depends(get_clock)`, override via `app.dependency_overrides`.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime:
        """Current moment, timezone-aware, in UTC."""
        ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(tz=UTC)


@dataclass
class FixedClock:
    """Deterministic clock for tests: time moves only when you say so."""

    current: datetime

    def __post_init__(self) -> None:
        if self.current.tzinfo is None:
            raise ValueError("FixedClock needs a timezone-aware datetime")
        self.current = self.current.astimezone(UTC)

    def now(self) -> datetime:
        return self.current

    def advance(self, delta: timedelta) -> None:
        self.current += delta


@lru_cache
def get_clock() -> Clock:
    return SystemClock()
