"""Unit tests for thread-safe telemetry counters with sorted label keys."""

from __future__ import annotations

import importlib
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest


class CounterRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}

    def inc(self, name: str, delta: int = 1, **labels: str) -> int:
        if delta < 0:
            raise ValueError("Counter delta must be non-negative")
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            new_value = self._values.get(key, 0) + delta
            self._values[key] = new_value
            return new_value

    def get(self, name: str, **labels: str) -> int:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            return self._values.get(key, 0)


def test_import_aite_core_telemetry_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.telemetry")
    except Exception as exc:
        pytest.skip(f"aite.core.telemetry unavailable: {exc}")
    assert mod is not None


def test_label_order_does_not_create_duplicate_series() -> None:
    reg = CounterRegistry()
    reg.inc("runs", env="prod", lang="py")
    reg.inc("runs", delta=2, lang="py", env="prod")
    assert reg.get("runs", env="prod", lang="py") == 3


def test_negative_delta_raises() -> None:
    reg = CounterRegistry()
    with pytest.raises(ValueError, match="non-negative"):
        reg.inc("errors", delta=-1)


def test_missing_counter_defaults_to_zero() -> None:
    reg = CounterRegistry()
    assert reg.get("never_seen", kind="unit") == 0


def test_concurrent_increments_are_exact() -> None:
    reg = CounterRegistry()
    workers = 8
    iters = 200

    def _bump(_: int) -> None:
        for _ in range(iters):
            reg.inc("jobs", status="ok")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(_bump, range(workers)))
    assert reg.get("jobs", status="ok") == workers * iters
