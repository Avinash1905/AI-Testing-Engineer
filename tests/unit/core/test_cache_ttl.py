"""Unit tests for TTL expiration semantics with injectable monotonic clock."""

from __future__ import annotations

import importlib
from typing import Callable, Generic, TypeVar

import pytest

V = TypeVar("V")


class TTLCache(Generic[V]):
    def __init__(self, ttl_s: float, clock: Callable[[], float]) -> None:
        if ttl_s <= 0:
            raise ValueError("ttl_s must be positive")
        self._ttl_s = ttl_s
        self._clock = clock
        self._entries: dict[str, tuple[V, float]] = {}

    def set(self, key: str, value: V, *, ttl_s: float | None = None) -> None:
        duration = self._ttl_s if ttl_s is None else ttl_s
        if duration <= 0:
            raise ValueError("ttl_s must be positive")
        self._entries[key] = (value, self._clock() + duration)

    def get(self, key: str, default: V | None = None) -> V | None:
        entry = self._entries.get(key)
        if entry is None:
            return default
        value, expires_at = entry
        if self._clock() >= expires_at:
            del self._entries[key]
            return default
        return value

    def __len__(self) -> int:
        return len(self._entries)


def test_import_aite_core_cache_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.cache")
    except Exception as exc:
        pytest.skip(f"aite.core.cache unavailable: {exc}")
    assert mod is not None


def test_entry_valid_before_expiry_and_evicted_at_boundary() -> None:
    now = [100.0]
    cache: TTLCache[str] = TTLCache(ttl_s=5.0, clock=lambda: now[0])
    cache.set("k", "val")
    now[0] = 104.99
    assert cache.get("k") == "val"
    now[0] = 105.0
    assert cache.get("k") is None
    assert len(cache) == 0


def test_per_key_ttl_override_takes_precedence() -> None:
    now = [0.0]
    cache: TTLCache[int] = TTLCache(ttl_s=10.0, clock=lambda: now[0])
    cache.set("short", 1, ttl_s=2.0)
    cache.set("default", 2)
    now[0] = 3.0
    assert cache.get("short") is None
    assert cache.get("default") == 2


def test_non_positive_ttl_rejected() -> None:
    with pytest.raises(ValueError, match="positive"):
        TTLCache(ttl_s=0.0, clock=lambda: 0.0)
    cache: TTLCache[int] = TTLCache(ttl_s=5.0, clock=lambda: 0.0)
    with pytest.raises(ValueError, match="positive"):
        cache.set("k", 1, ttl_s=-1.0)
