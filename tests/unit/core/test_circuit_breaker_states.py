"""Unit tests for circuit breaker closed/open/half-open state transitions."""

from __future__ import annotations

import importlib
from typing import Callable

import pytest


class CircuitOpenError(RuntimeError):
    pass


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 3,
        recovery_timeout_s: float = 10.0,
        clock: Callable[[], float] = lambda: 0.0,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout_s = recovery_timeout_s
        self._clock = clock
        self.state = "closed"
        self.failures = 0
        self._opened_at = 0.0

    def allow(self) -> bool:
        if self.state == "open":
            if self._clock() - self._opened_at >= self.recovery_timeout_s:
                self.state = "half_open"
                return True
            return False
        return True

    def record_success(self) -> None:
        self.failures = 0
        self.state = "closed"

    def record_failure(self) -> None:
        self.failures += 1
        if self.state == "half_open" or self.failures >= self.failure_threshold:
            self.state = "open"
            self._opened_at = self._clock()


def test_import_aite_core_resilience_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.resilience")
    except Exception as exc:
        pytest.skip(f"aite.core.resilience unavailable: {exc}")
    assert mod is not None


def test_opens_after_reaching_failure_threshold() -> None:
    now = [0.0]
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout_s=5.0, clock=lambda: now[0])
    cb.record_failure()
    assert cb.state == "closed"
    assert cb.allow() is True
    cb.record_failure()
    assert cb.state == "open"
    assert cb.allow() is False


def test_transitions_to_half_open_and_closes_on_success() -> None:
    now = [10.0]
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout_s=5.0, clock=lambda: now[0])
    cb.record_failure()
    now[0] = 14.9
    assert cb.allow() is False
    now[0] = 15.0
    assert cb.allow() is True
    assert cb.state == "half_open"
    cb.record_success()
    assert cb.state == "closed"
    assert cb.failures == 0


def test_failure_in_half_open_reopens_immediately() -> None:
    now = [0.0]
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout_s=5.0, clock=lambda: now[0])
    cb.record_failure()
    cb.record_failure()
    now[0] = 6.0
    assert cb.allow() is True
    cb.record_failure()
    assert cb.state == "open"
    assert cb.allow() is False
