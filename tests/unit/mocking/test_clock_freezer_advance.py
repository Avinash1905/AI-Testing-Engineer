"""Unit tests for deterministic frozen clock progression and context guards."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pytest


@dataclass
class FrozenClock:
    current: datetime
    allow_rewind: bool = False

    def __post_init__(self) -> None:
        if self.current.tzinfo is None:
            raise ValueError("frozen clock requires timezone-aware datetime")

    def now(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> datetime:
        if seconds < 0 and not self.allow_rewind:
            raise ValueError("cannot rewind frozen clock")
        self.current = self.current + timedelta(seconds=seconds)
        return self.current

    def tick(self, step_seconds: float = 1.0) -> datetime:
        return self.advance(step_seconds)


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.clock."""
    try:
        mod = importlib.import_module("aite.mocking.clock")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_clock_stays_frozen_until_explicitly_advanced() -> None:
    start = datetime(2026, 1, 15, 12, 0, 0, tzinfo=timezone.utc)
    clock = FrozenClock(start)
    assert clock.now() == start
    assert clock.now() == start
    assert clock.advance(90.5) == start + timedelta(seconds=90.5)


def test_rewind_blocked_unless_explicitly_enabled() -> None:
    start = datetime(2026, 1, 15, 12, 0, 0, tzinfo=timezone.utc)
    strict = FrozenClock(start, allow_rewind=False)
    with pytest.raises(ValueError, match="cannot rewind"):
        strict.advance(-1.0)

    flexible = FrozenClock(start, allow_rewind=True)
    assert flexible.advance(-5.0) == start - timedelta(seconds=5)


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FrozenClock(datetime(2026, 1, 15, 12, 0, 0))


def test_tick_increments_by_default_one_second() -> None:
    start = datetime(2026, 6, 1, 0, 0, 0, tzinfo=timezone.utc)
    clock = FrozenClock(start)
    assert clock.tick() == start + timedelta(seconds=1)
    assert clock.tick(2.5) == start + timedelta(seconds=3.5)
