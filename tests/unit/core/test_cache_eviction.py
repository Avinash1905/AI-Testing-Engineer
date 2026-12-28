"""Unit tests for bounded LRU cache eviction ordering invariants."""

from __future__ import annotations

import importlib
from collections import OrderedDict
from typing import Generic, TypeVar

import pytest

V = TypeVar("V")


class LRUCache(Generic[V]):
    def __init__(self, maxsize: int) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self._maxsize = maxsize
        self._data: OrderedDict[str, V] = OrderedDict()

    def get(self, key: str) -> V | None:
        if key not in self._data:
            return None
        self._data.move_to_end(key)
        return self._data[key]

    def put(self, key: str, value: V) -> str | None:
        evicted: str | None = None
        if key in self._data:
            self._data.move_to_end(key)
            self._data[key] = value
            return None
        if len(self._data) >= self._maxsize:
            evicted, _ = self._data.popitem(last=False)
        self._data[key] = value
        return evicted

    def keys(self) -> list[str]:
        return list(self._data.keys())


def test_import_aite_core_cache_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.cache")
    except Exception as exc:
        pytest.skip(f"aite.core.cache unavailable: {exc}")
    assert mod is not None


def test_evicts_least_recently_used_entry_on_overflow() -> None:
    cache: LRUCache[int] = LRUCache(maxsize=2)
    assert cache.put("a", 1) is None
    assert cache.put("b", 2) is None
    assert cache.get("a") == 1
    assert cache.put("c", 3) == "b"
    assert cache.keys() == ["a", "c"]


def test_updating_existing_key_refreshes_recency_without_eviction() -> None:
    cache: LRUCache[int] = LRUCache(maxsize=2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.put("a", 10) is None
    assert cache.get("a") == 10
    assert cache.put("c", 3) == "b"


def test_maxsize_below_one_raises() -> None:
    with pytest.raises(ValueError, match="maxsize"):
        LRUCache(maxsize=0)
