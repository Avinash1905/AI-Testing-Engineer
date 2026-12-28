"""Deterministic clock freezer with monotonic advancement and scheduled events."""

from __future__ import annotations

import heapq
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterator, Protocol, runtime_checkable


@runtime_checkable
class ClockProtocol(Protocol):
    """Minimal time source interface injectable into production and test code."""

    def now(self) -> datetime:
        """Return the current timezone-aware UTC datetime."""

    def timestamp(self) -> float:
        """Return current POSIX epoch seconds."""

    def monotonic(self) -> float:
        """Return a monotonically non-decreasing clock reading in seconds."""


class SystemClock:
    """Default production clock backed by the operating system."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def timestamp(self) -> float:
        return time.time()

    def monotonic(self) -> float:
        return time.monotonic()


@dataclass(order=True, slots=True)
class ScheduledEvent:
    """Callback scheduled to fire when a :class:`FrozenClock` reaches ``fire_at``."""

    fire_at: float
    sequence: int
    label: str = field(compare=False)
    callback: Callable[[], None] = field(compare=False)


class FrozenClock:
    """Controllable, thread-safe clock for deterministic time-sensitive tests."""

    def __init__(
        self,
        initial: datetime | float | str = "2026-01-01T00:00:00+00:00",
        auto_tick_seconds: float = 0.0,
    ) -> None:
        if auto_tick_seconds < 0:
            raise ValueError("auto_tick_seconds cannot be negative")
        self._lock = threading.Lock()
        self._current_dt = self._coerce_datetime(initial)
        self._monotonic = 0.0
        self._auto_tick = auto_tick_seconds
        self._events: list[ScheduledEvent] = []
        self._event_seq = 0
        self._history: list[datetime] = [self._current_dt]

    @staticmethod
    def _coerce_datetime(value: datetime | float | str) -> datetime:
        if isinstance(value, datetime):
            if value.tzinfo is None:
                return value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc)
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        if isinstance(value, str):
            normalized = value.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(normalized)
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        raise TypeError(f"Unsupported datetime value: {type(value).__name__}")

    def now(self) -> datetime:
        """Return current frozen UTC datetime (advancing by ``auto_tick`` if set)."""
        with self._lock:
            current = self._current_dt
            if self._auto_tick > 0:
                self._current_dt = current + timedelta(seconds=self._auto_tick)
                self._monotonic += self._auto_tick
            return current

    def timestamp(self) -> float:
        """Return current frozen POSIX epoch timestamp in seconds."""
        return self.now().timestamp()

    def monotonic(self) -> float:
        """Return monotonic elapsed seconds controlled by this clock."""
        with self._lock:
            value = self._monotonic
            if self._auto_tick > 0:
                self._monotonic += self._auto_tick
                self._current_dt += timedelta(seconds=self._auto_tick)
            return value

    def isoformat(self) -> str:
        """Return current frozen timestamp as an ISO-8601 UTC string."""
        return self.now().isoformat()

    def schedule_in(
        self,
        delay_seconds: float,
        callback: Callable[[], None],
        label: str = "scheduled",
    ) -> ScheduledEvent:
        """Schedule ``callback`` to fire once clock advances by ``delay_seconds``."""
        if delay_seconds < 0:
            raise ValueError("delay_seconds cannot be negative")
        with self._lock:
            self._event_seq += 1
            event = ScheduledEvent(
                fire_at=self._monotonic + delay_seconds,
                sequence=self._event_seq,
                label=label,
                callback=callback,
            )
            heapq.heappush(self._events, event)
            return event

    def _fire_due_events(self) -> list[str]:
        due: list[ScheduledEvent] = []
        with self._lock:
            while self._events and self._events[0].fire_at <= self._monotonic:
                due.append(heapq.heappop(self._events))
        fired_labels: list[str] = []
        for event in due:
            event.callback()
            fired_labels.append(event.label)
        return fired_labels

    def advance(
        self,
        delta: timedelta | float | None = None,
        *,
        seconds: float = 0.0,
        minutes: float = 0.0,
        hours: float = 0.0,
        days: float = 0.0,
    ) -> datetime:
        """Advance both wall and monotonic clocks forward and fire due events."""
        if isinstance(delta, timedelta):
            step = delta
        elif isinstance(delta, (int, float)):
            step = timedelta(seconds=float(delta))
        else:
            step = timedelta(seconds=seconds, minutes=minutes, hours=hours, days=days)

        total_seconds = step.total_seconds()
        if total_seconds < 0:
            raise ValueError("Cannot advance clock backwards; use jump_to() for wall time")

        with self._lock:
            self._current_dt += step
            self._monotonic += total_seconds
            self._history.append(self._current_dt)
            updated = self._current_dt

        self._fire_due_events()
        return updated

    def jump_to(self, target: datetime | float | str) -> datetime:
        """Set wall clock directly to ``target`` while preserving monotonic ordering."""
        new_dt = self._coerce_datetime(target)
        with self._lock:
            delta_s = (new_dt - self._current_dt).total_seconds()
            if delta_s > 0:
                self._monotonic += delta_s
            self._current_dt = new_dt
            self._history.append(new_dt)
        self._fire_due_events()
        return new_dt

    def sleep(self, seconds: float) -> None:
        """Drop-in deterministic replacement for ``time.sleep``."""
        if seconds < 0:
            raise ValueError("sleep duration cannot be negative")
        self.advance(seconds=seconds)

    @property
    def pending_events(self) -> int:
        with self._lock:
            return len(self._events)

    @property
    def history(self) -> tuple[datetime, ...]:
        with self._lock:
            return tuple(self._history)

    @contextmanager
    def offset(self, delta: timedelta | float) -> Iterator[datetime]:
        """Temporarily shift the frozen clock and restore its original value on exit."""
        step = delta if isinstance(delta, timedelta) else timedelta(seconds=float(delta))
        with self._lock:
            prev_dt = self._current_dt
            prev_mono = self._monotonic
            self._current_dt = prev_dt + step
            self._monotonic = prev_mono + max(0.0, step.total_seconds())
            shifted = self._current_dt
        try:
            yield shifted
        finally:
            with self._lock:
                self._current_dt = prev_dt
                self._monotonic = prev_mono
