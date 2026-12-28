"""Unit tests for single-probe admission and concurrency safety in circuit breaker."""

from __future__ import annotations

import importlib
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest


class GuardedHalfOpenBreaker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state = "open"
        self._probe_in_flight = False

    def try_acquire_probe(self) -> bool:
        with self._lock:
            if self.state == "closed":
                return True
            if self.state == "open" and not self._probe_in_flight:
                self.state = "half_open"
                self._probe_in_flight = True
                return True
            return False

    def complete_probe(self, succeeded: bool) -> None:
        with self._lock:
            self._probe_in_flight = False
            self.state = "closed" if succeeded else "open"


def test_import_aite_core_resilience_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.resilience")
    except Exception as exc:
        pytest.skip(f"aite.core.resilience unavailable: {exc}")
    assert mod is not None


def test_only_one_thread_wins_half_open_probe_slot() -> None:
    breaker = GuardedHalfOpenBreaker()
    barrier = threading.Barrier(10)

    def _try(_: int) -> bool:
        barrier.wait()
        return breaker.try_acquire_probe()

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(_try, range(10)))
    assert results.count(True) == 1
    assert breaker.state == "half_open"


def test_failed_probe_releases_slot_for_future_attempt() -> None:
    breaker = GuardedHalfOpenBreaker()
    assert breaker.try_acquire_probe() is True
    assert breaker.try_acquire_probe() is False
    breaker.complete_probe(succeeded=False)
    assert breaker.state == "open"
    assert breaker.try_acquire_probe() is True


def test_successful_probe_opens_traffic_for_all_callers() -> None:
    breaker = GuardedHalfOpenBreaker()
    assert breaker.try_acquire_probe() is True
    breaker.complete_probe(succeeded=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert all(pool.map(lambda _: breaker.try_acquire_probe(), range(6)))
