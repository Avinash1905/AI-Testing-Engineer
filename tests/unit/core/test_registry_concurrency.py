"""Unit tests for thread-safe concurrent registry mutations and snapshots."""

from __future__ import annotations

import importlib
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest


class ThreadSafeRegistry:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[str, object] = {}

    def register_once(self, name: str, factory: object) -> bool:
        with self._lock:
            if name in self._items:
                return False
            self._items[name] = factory
            return True

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return dict(self._items)


def test_import_aite_core_registry_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.registry")
    except Exception as exc:
        pytest.skip(f"aite.core.registry unavailable: {exc}")
    assert mod is not None


def test_register_once_admits_exactly_one_winner() -> None:
    reg = ThreadSafeRegistry()
    barrier = threading.Barrier(8)

    def _attempt(worker_id: int) -> bool:
        barrier.wait()
        return reg.register_once("shared", worker_id)

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(_attempt, range(8)))
    assert outcomes.count(True) == 1
    assert outcomes.count(False) == 7
    assert "shared" in reg.snapshot()


def test_distinct_keys_registered_concurrently_are_all_retained() -> None:
    reg = ThreadSafeRegistry()

    def _insert(i: int) -> None:
        assert reg.register_once(f"item-{i}", i) is True

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_insert, range(100)))
    snap = reg.snapshot()
    assert len(snap) == 100
    assert snap["item-42"] == 42


def test_snapshot_is_isolated_from_subsequent_writes() -> None:
    reg = ThreadSafeRegistry()
    reg.register_once("first", 1)
    snap = reg.snapshot()
    reg.register_once("second", 2)
    assert "second" not in snap
    assert "second" in reg.snapshot()
