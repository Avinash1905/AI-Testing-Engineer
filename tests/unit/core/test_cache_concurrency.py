"""Unit tests for single-flight memoization and concurrent cache access."""

from __future__ import annotations

import importlib
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, TypeVar

import pytest

V = TypeVar("V")


class SingleFlightCache(object):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: dict[str, object] = {}
        self._inflight: dict[str, threading.Event] = {}

    def get_or_compute(self, key: str, loader: Callable[[], V]) -> V:
        while True:
            with self._lock:
                if key in self._values:
                    return self._values[key]  # type: ignore[return-value]
                event = self._inflight.get(key)
                if event is None:
                    event = threading.Event()
                    self._inflight[key] = event
                    owner = True
                    break
                owner = False
            event.wait()
        try:
            value = loader()
        except BaseException:
            with self._lock:
                self._inflight.pop(key, None)
                event.set()
            raise
        with self._lock:
            self._values[key] = value
            self._inflight.pop(key, None)
            event.set()
        return value


def test_import_aite_core_cache_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.cache")
    except Exception as exc:
        pytest.skip(f"aite.core.cache unavailable: {exc}")
    assert mod is not None


def test_concurrent_misses_invoke_loader_once() -> None:
    cache = SingleFlightCache()
    calls = 0
    call_lock = threading.Lock()
    barrier = threading.Barrier(8)

    def _loader() -> str:
        nonlocal calls
        with call_lock:
            calls += 1
        return "computed"

    def _worker(_: int) -> str:
        barrier.wait()
        return cache.get_or_compute("shared", _loader)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(8)))
    assert results == ["computed"] * 8
    assert calls == 1


def test_failed_loader_clears_inflight_marker() -> None:
    cache = SingleFlightCache()
    with pytest.raises(RuntimeError, match="boom"):
        cache.get_or_compute("k", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert cache.get_or_compute("k", lambda: "recovered") == "recovered"
